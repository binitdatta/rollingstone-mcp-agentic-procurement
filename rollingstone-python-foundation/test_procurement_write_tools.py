"""Pure bridge tests: no MCP SDK, Java, MySQL or Keycloak required."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock
from rollingstone_mcp.procurement_write_tools import execute

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.roles={'procurement.read','procurement.draft','procurement.submit'}
        self.principal=NS(subject='alex-sub',realm_roles=self.roles,has_role=self.roles.__contains__)
        self.delegated=Mock(); self.delegated.get_access_token.return_value='delegated';self.delegated.get_authorization_header.return_value='Bearer delegated'
        self.exchanger=Mock();self.exchanger.exchange_token.return_value=self.delegated
        self.validator=Mock();self.validator.validate_token.return_value=NS(subject='alex-sub',audiences=('procurement-api',),realm_roles=self.roles.copy())
        self.client=Mock(); self.number='PR-'+'a'*32
        self.result={'success':True,'data':{'requisitionNumber':self.number,'status':'DRAFT','authorization':'NOT_AUTHORIZED','estimatedAmount':600}}
        self.client.post.return_value=NS(status_code=200,json=lambda:self.result)
        self.args={'offer_code':'OFFER-1','quantity':60,'required_by':'2026-12-22','justification':'Reviewed requirement','decision_reference':'DEC-1','idempotency_key':'draft-1'}
        self.headers={'X-Correlation-ID':'step110-test'}
    def call(self,op='create',args=None):
        return execute(op,self.args if args is None else args,principal=self.principal,token='incoming',exchanger=self.exchanger,client=self.client,api='http://127.0.0.1:19999/api/v1',headers=self.headers,downstream_validator=self.validator)
    def deny(self,status,code):
        r=self.call();self.assertEqual((r['success'],r['httpStatus'],r['errorCode']),(False,status,code));self.client.post.assert_not_called()
    def test_draft(self):
        r=self.call();self.assertTrue(r['success']);self.assertEqual(r['data'],self.result['data'])
        self.exchanger.exchange_token.assert_called_once_with(subject_token='incoming',audience='procurement-api')
        self.validator.validate_token.assert_called_once_with('delegated')
        self.client.post.assert_called_once_with('http://127.0.0.1:19999/api/v1/procurement/transactions/requisitions',headers={'X-Correlation-ID':'step110-test','Authorization':'Bearer delegated','Idempotency-Key':'draft-1','Accept-Encoding':'identity'},json={'offerCode':'OFFER-1','quantity':60,'requiredBy':'2026-12-22','justification':'Reviewed requirement','decisionReference':'DEC-1'})
    def test_submit(self):
        self.result['data']['status']='PENDING_APPROVAL'; self.assertTrue(self.call('submit',{'requisition_number':self.number,'idempotency_key':'submit-1'})['success'])
        self.assertTrue(self.client.post.call_args.args[0].endswith('/'+self.number+'/submit'));self.assertNotIn('json',self.client.post.call_args.kwargs)
    def test_cancel(self):
        self.result['data']['status']='CANCELLED';self.assertTrue(self.call('cancel',{'requisition_number':self.number,'idempotency_key':'cancel-1'})['success']);self.assertTrue(self.client.post.call_args.args[0].endswith('/cancel'))
    def test_read_only(self):
        self.roles.intersection_update({'procurement.read'});self.deny(403,'INSUFFICIENT_TOOL_ROLE');self.exchanger.exchange_token.assert_not_called()
    def test_draft_only_cannot_transition(self):
        self.roles.remove('procurement.submit')
        for op in ('submit','cancel'): self.assertEqual(self.call(op,{'requisition_number':self.number,'idempotency_key':'x'})['httpStatus'],403)
        self.exchanger.exchange_token.assert_not_called();self.client.post.assert_not_called()
    def test_extra_price(self):
        self.args['unit_price']=0.01;self.deny(400,'INVALID_ARGUMENTS')
    def test_extra_actor(self):
        self.args['actor']='manager';self.deny(400,'INVALID_ARGUMENTS')
    def test_bool_quantity(self):
        self.args['quantity']=True;self.deny(400,'INVALID_ARGUMENTS')
    def test_negative_quantity(self):
        self.args['quantity']=-1;self.deny(400,'INVALID_ARGUMENTS')
    def test_bad_date(self):
        self.args['required_by']='20261222';self.deny(400,'INVALID_REQUIRED_DATE')
    def test_bad_key(self):
        self.args['idempotency_key']='x'*101;self.deny(400,'INVALID_IDEMPOTENCY_KEY')
    def test_path_injection(self):
        self.assertEqual(self.call('submit',{'requisition_number':'../../admin','idempotency_key':'x'})['httpStatus'],400);self.client.post.assert_not_called()
    def test_subject_changed(self):
        self.validator.validate_token.return_value.subject='other';self.deny(502,'TOKEN_EXCHANGE_FAILED')
    def test_wrong_audience(self):
        self.validator.validate_token.return_value.audiences=('procurement-api','inventory-api');self.deny(502,'TOKEN_EXCHANGE_FAILED')
    def test_escalation(self):
        self.validator.validate_token.return_value.realm_roles.add('procurement.approve');self.deny(502,'TOKEN_EXCHANGE_FAILED')
    def test_missing_role_in_exchange(self):
        self.validator.validate_token.return_value.realm_roles.remove('procurement.draft');self.deny(502,'TOKEN_EXCHANGE_FAILED')
    def test_unverified_exchange(self):
        self.validator.validate_token.side_effect=RuntimeError('jwt invalid');self.deny(502,'TOKEN_EXCHANGE_FAILED')
    def test_exchange_failure(self):
        self.exchanger.exchange_token.side_effect=RuntimeError('token error');self.deny(502,'TOKEN_EXCHANGE_FAILED')
    def test_conflict(self):
        self.client.post.return_value=NS(status_code=409);r=self.call();self.assertEqual(r['httpStatus'],409);self.assertFalse(r['outcomeUnknown']);self.client.post.assert_called_once()
    def test_timeout_no_retry(self):
        self.client.post.side_effect=TimeoutError();r=self.call();self.assertTrue(r['outcomeUnknown']);self.assertTrue(r['retryWithSameKey']);self.client.post.assert_called_once()
    def test_backend_500_no_retry(self):
        self.client.post.return_value=NS(status_code=500);r=self.call();self.assertTrue(r['outcomeUnknown']);self.client.post.assert_called_once()
    def test_invalid_success_body(self):
        self.result['data']['authorization']='AUTHORIZED';r=self.call();self.assertTrue(r['outcomeUnknown']);self.assertEqual(r['errorCode'],'INVALID_TRANSACTION_RESPONSE')
    def test_invalid_transition_identity(self):
        self.result['data']['status']='PENDING_APPROVAL';self.result['data']['requisitionNumber']='PR-'+'b'*32;self.assertTrue(self.call('submit',{'requisition_number':self.number,'idempotency_key':'x'})['outcomeUnknown'])
    def test_invalid_json(self):
        self.client.post.return_value=Mock(status_code=200);self.client.post.return_value.json.side_effect=ValueError();self.assertTrue(self.call()['outcomeUnknown'])

if __name__=='__main__': unittest.main()
