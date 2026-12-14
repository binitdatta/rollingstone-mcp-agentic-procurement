import getpass, json, os, sys
from pathlib import Path
from urllib.request import Request, urlopen, build_opener, ProxyHandler
from urllib.parse import urlencode, quote
from urllib.error import HTTPError
from dotenv import dotenv_values, set_key
import jwt

BASE='http://localhost:8080'
REALM='rollingstone-procurement'
ROOT=f'/admin/realms/{REALM}'
ENV=Path.cwd()/'.env'
OPENER=build_opener(ProxyHandler({}))
admin_token=None

def call(method,path,body=None,form=None,admin=True):
    headers={'Accept':'application/json'}
    if admin: headers['Authorization']='Bearer '+admin_token
    data=None
    if form is not None:
        data=urlencode(form).encode(); headers['Content-Type']='application/x-www-form-urlencoded'
    elif body is not None:
        data=json.dumps(body).encode(); headers['Content-Type']='application/json'
    try:
        with OPENER.open(Request(BASE+path,data=data,headers=headers,method=method),timeout=30) as r:
            raw=r.read(); return json.loads(raw) if raw else None
    except HTTPError as e:
        raise RuntimeError(f'{method} {path}: HTTP {e.code}') from None

def get(path): return call('GET',ROOT+path)
def post(path,body): return call('POST',ROOT+path,body)
def put(path,body=None): return call('PUT',ROOT+path,body)
def client(name):
    matches=[c for c in get('/clients?'+urlencode({'clientId':name})) if c['clientId']==name]
    return matches[0] if matches else None

def mapper(name,kind,config):
    return {'name':name,'protocol':'openid-connect','protocolMapper':kind,'consentRequired':False,'config':config}
def aud(target):
    return mapper('audience-'+target,'oidc-audience-mapper',{'included.client.audience':target,'access.token.claim':'true','id.token.claim':'false'})
def ensure_mapper(path, desired):
    existing=get(path)
    same=next((m for m in existing if m['name']==desired['name']),None)
    if same:
        if same['protocolMapper']!=desired['protocolMapper'] or any(same.get('config',{}).get(k)!=v for k,v in desired['config'].items()):
            put(path+'/'+same['id'],dict(desired,id=same['id']))
    else: post(path,desired)

def token(realm,form): return call('POST',f'/realms/{realm}/protocol/openid-connect/token',form=form,admin=False)['access_token']
def claims(t): return jwt.decode(t,options={'verify_signature':False})
def audiences(c): return {c['aud']} if isinstance(c.get('aud'),str) else set(c.get('aud',[]))

def main():
    global admin_token
    if not ENV.is_file(): raise RuntimeError('Run from rollingstone-python-foundation with existing .env')
    ai_secret=dotenv_values(ENV).get('ROLLINGSTONE_AI_CLIENT_SECRET')
    if not ai_secret: raise RuntimeError('AI client secret missing in .env')
    user=input('Keycloak admin username [admin]: ').strip() or 'admin'
    admin_token=token('master',{'grant_type':'password','client_id':'admin-cli','username':user,'password':getpass.getpass('Keycloak admin password: ')})
    ai=client('ai-procurement-employee'); supplier=client('supplier-mcp')
    if not ai or not supplier: raise RuntimeError('Existing AI and Supplier clients required')
    role=get('/roles/procurement.read')
    actor=get('/clients/'+ai['id']+'/service-account-user')
    effective=get('/users/'+actor['id']+'/role-mappings/realm/composite')
    if not any(r['name']=='procurement.read' for r in effective): raise RuntimeError('AI employee does not have procurement.read; no new actor permissions granted')
    config=json.loads(Path(__file__).with_name('procurement-partial-import.json').read_text())
    if not client('procurement-api') or not client('procurement-mcp'):
        post('/partialImport',config)
    api=client('procurement-api'); mcp=client('procurement-mcp'); mid=mcp['id']; mp='/clients/'+mid
    # Configure only the procurement MCP client. Preserve its existing secret.
    desired=config['clients'][1]
    attrs=dict(mcp.get('attributes') or {}); attrs.update(desired['attributes'])
    update={k:v for k,v in desired.items() if k not in ('protocolMappers','defaultClientScopes','optionalClientScopes','attributes')}
    put(mp,dict(update,id=mid,attributes=attrs))
    # Reuse the working supplier client's realm-role mapper configuration.
    supplier_mappers=get('/clients/'+supplier['id']+'/protocol-mappers/models')
    role_mapper=next((m for m in supplier_mappers if m['protocolMapper']=='oidc-usermodel-realm-role-mapper' and m.get('config',{}).get('claim.name')=='realm_access.roles'),None)
    if role_mapper is None: raise RuntimeError('Working supplier dedicated realm role mapper not found')
    ensure_mapper(mp+'/protocol-mappers/models',{k:v for k,v in role_mapper.items() if k!='id'})
    ensure_mapper(mp+'/protocol-mappers/models',aud('procurement-api'))
    direct=get(mp+'/scope-mappings/realm')
    extra=[r for r in direct if r['name']!='procurement.read']
    if extra: call('DELETE',ROOT+mp+'/scope-mappings/realm',extra)
    if not any(r['name']=='procurement.read' for r in direct): post(mp+'/scope-mappings/realm',[role])
    # Remove default/optional scopes from the dedicated exchange client to avoid unrelated audiences/roles.
    for kind in ('default','optional'):
        for scope in get(mp+'/'+kind+'-client-scopes'):
            call('DELETE',ROOT+mp+'/'+kind+'-client-scopes/'+scope['id'])
    scopes=get('/client-scopes')
    scope=next((s for s in scopes if s['name']=='access-procurement-mcp'),None)
    if not scope:
        post('/client-scopes',{'name':'access-procurement-mcp','protocol':'openid-connect','attributes':{'include.in.token.scope':'true','display.on.consent.screen':'false'}})
        scope=next(s for s in get('/client-scopes') if s['name']=='access-procurement-mcp')
    sp='/client-scopes/'+scope['id']
    # Scope is procurement-specific; refuse unexpected audience mappers instead of deleting them.
    existing=get(sp+'/protocol-mappers/models')
    for m in existing:
        if m['protocolMapper']=='oidc-audience-mapper' and m.get('config',{}).get('included.client.audience')!='procurement-mcp':
            raise RuntimeError('Unexpected audience mapper on existing procurement scope; refusing to overwrite')
    if not any(m['protocolMapper']=='oidc-audience-mapper' and m.get('config',{}).get('included.client.audience')=='procurement-mcp' and m.get('config',{}).get('access.token.claim')=='true' for m in existing):
        ensure_mapper(sp+'/protocol-mappers/models',aud('procurement-mcp'))
    ap='/clients/'+ai['id']; defaults=get(ap+'/default-client-scopes')
    if any(s['id']==scope['id'] for s in defaults): call('DELETE',ROOT+ap+'/default-client-scopes/'+scope['id'])
    put(ap+'/optional-client-scopes/'+scope['id'])
    secret=get(mp+'/client-secret')['value']
    subject=token(REALM,{'grant_type':'client_credentials','client_id':ai['clientId'],'client_secret':ai_secret,'scope':'access-procurement-mcp'})
    sc=claims(subject)
    assert audiences(sc)=={'procurement-mcp'}, 'Unexpected subject token audience'
    assert 'procurement.read' in sc.get('realm_access',{}).get('roles',[])
    assert 'access-procurement-mcp' in sc.get('scope','').split()
    exchanged=token(REALM,{'grant_type':'urn:ietf:params:oauth:grant-type:token-exchange','client_id':'procurement-mcp','client_secret':secret,'subject_token':subject,'subject_token_type':'urn:ietf:params:oauth:token-type:access_token','requested_token_type':'urn:ietf:params:oauth:token-type:access_token','audience':'procurement-api'})
    ec=claims(exchanged)
    assert audiences(ec)=={'procurement-api'}, 'Unexpected exchanged audience'
    assert ec['sub']==sc['sub'] and ec['azp']=='procurement-mcp'
    assert set(ec.get('realm_access',{}).get('roles',[]))=={'procurement.read'}, 'Unexpected exchanged roles'
    for t, expected in ((subject,401),(exchanged,200)):
        req=Request('http://localhost:8083/api/v1/purchase-orders',headers={'Authorization':'Bearer '+t})
        try:
            with OPENER.open(req,timeout=30) as r: status=r.status; data=json.load(r)
        except HTTPError as e: status=e.code; data={}
        assert status==expected, f'Procurement API expected {expected}, got {status}'
        print(f'PASS: Procurement API HTTP {status}')
        if status==200: print('Purchase orders:',data.get('data',{}).get('totalElements','not reported'))
    os.chmod(ENV,0o600); set_key(str(ENV),'ROLLINGSTONE_PROCUREMENT_MCP_CLIENT_SECRET',secret); os.chmod(ENV,0o600)
    print('PASS: procurement-mcp audience, exchange, actor preservation and least privilege')
    print('PASS: Procurement MCP secret saved to .env; no secrets displayed')

if __name__=='__main__':
    try: main()
    except Exception as e: sys.exit(f'Provisioning stopped: {type(e).__name__}: {e}')
