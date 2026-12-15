"""Fixed-path, fail-closed transaction bridge. No automatic retries or price inputs."""
import re
from datetime import date

CODE = re.compile(r'[A-Za-z0-9._:-]+')
KEY = re.compile(r'[A-Za-z0-9._:-]{1,100}')
ROLES = {'create':'procurement.draft','submit':'procurement.submit','cancel':'procurement.submit'}


def execute(operation, arguments, *, principal, token, exchanger, client, api, headers, downstream_validator, issuance_enabled=False):
    correlation = headers.get('X-Correlation-ID', headers.get('x-correlation-id',''))
    def failure(status, code, *, unknown=False):
        return {'success':False,'httpStatus':status,'errorCode':code,'correlationId':correlation,
                'outcomeUnknown':unknown,'retryWithSameKey':unknown}
    if operation not in ROLES or principal is None or not token or not principal.has_role(ROLES[operation]):
        return failure(403,'INSUFFICIENT_TOOL_ROLE')
    key = arguments.get('idempotency_key')
    if not isinstance(key,str) or not KEY.fullmatch(key):
        return failure(400,'INVALID_IDEMPOTENCY_KEY')
    body = None
    path = '/procurement/transactions/requisitions'
    if operation == 'create':
        if set(arguments) != {'offer_code','quantity','required_by','justification','decision_reference','idempotency_key'}:
            return failure(400,'INVALID_ARGUMENTS')
        offer,qty,day,why,ref = (arguments[k] for k in ('offer_code','quantity','required_by','justification','decision_reference'))
        def code(v,n): return isinstance(v,str) and len(v)<=n and CODE.fullmatch(v)
        if not code(offer,40) or not code(ref,128) or type(qty) is not int or not 1<=qty<=1_000_000 or not isinstance(why,str) or not why.strip() or len(why)>1000 or any(ord(c)<32 or 127<=ord(c)<=159 for c in why):
            return failure(400,'INVALID_ARGUMENTS')
        try:
            if not isinstance(day,str) or date.fromisoformat(day).isoformat()!=day: raise ValueError()
        except ValueError: return failure(400,'INVALID_REQUIRED_DATE')
        body={'offerCode':offer,'quantity':qty,'requiredBy':day,'justification':why,'decisionReference':ref}
    else:
        number=arguments.get('requisition_number')
        if set(arguments)!={'requisition_number','idempotency_key'} or not isinstance(number,str) or not re.fullmatch(r'PR-[A-Za-z0-9]{32}',number):
            return failure(400,'INVALID_REQUISITION_NUMBER')
        path += '/'+number+'/'+operation
    try:
        delegated=exchanger.exchange_token(subject_token=token,audience='procurement-api')
        if downstream_validator is None: raise ValueError('Missing downstream validator')
        identity=downstream_validator.validate_token(delegated.get_access_token())
        roles=set(identity.realm_roles)
        permitted={'procurement.read','procurement.draft','procurement.submit'}
        if identity.subject!=principal.subject or set(identity.audiences)!={'procurement-api'} or not roles<=set(principal.realm_roles) or not roles<=permitted or ROLES[operation] not in roles:
            raise ValueError('Delegation constraints violated')
    except Exception:
        return failure(502,'TOKEN_EXCHANGE_FAILED')
    try:
        options={'headers':{**headers,'Authorization':delegated.get_authorization_header(), 'Idempotency-Key':key,'Accept-Encoding':'identity'}}
        if body is not None: options['json']=body
        response=client.post(api+path,**options)
    except Exception:
        return failure(503,'TRANSACTION_OUTCOME_UNKNOWN',unknown=True)
    status=response.status_code
    if status!=200:
        # Do not propagate arbitrary backend exception details or retry a write automatically.
        return failure(status,'PROCUREMENT_HTTP_'+str(status),unknown=status not in (400,401,403,404,409,422))
    try:
        result=response.json()
        data=result['data']
        expected={'create':'DRAFT','submit':'PENDING_APPROVAL','cancel':'CANCELLED'}[operation]
        issued=(issuance_enabled and operation=='submit' and data.get('status')=='ISSUED' and data.get('authorization')=='AUTONOMOUS_ISSUED' and data.get('doaDecision')=='AUTONOMOUS_ELIGIBLE' and isinstance(data.get('poNumber'),str) and re.fullmatch(r'PO-[A-Za-z0-9]{32}',data['poNumber']))
        normal=data.get('status')==expected and data.get('authorization')=='NOT_AUTHORIZED'
        if result.get('success') is not True or not (normal or issued) or not re.fullmatch(r'PR-[A-Za-z0-9]{32}',data['requisitionNumber']):
            raise ValueError()
        if operation!='create' and data['requisitionNumber']!=number: raise ValueError()
    except Exception:
        return failure(502,'INVALID_TRANSACTION_RESPONSE',unknown=True)
    return {'success':True,'httpStatus':200,'data':data,'correlationId':correlation}
