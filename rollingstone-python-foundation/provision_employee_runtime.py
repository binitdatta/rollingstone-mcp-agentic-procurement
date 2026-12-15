"""Provision a dedicated execution-only service account using established IAM helpers."""
import getpass, json, os
from pathlib import Path
import provision_inventory_iam as k

NAME='ai-employee-runtime-client'
ROLE='ai-employee.execute'
AUD='ai-employee-api'
def main():
    k.admin_token=k.token('master',{'grant_type':'password','client_id':'admin-cli','username':input('Keycloak admin [admin]: ').strip() or 'admin','password':getpass.getpass('Keycloak admin password: ')})
    role=k.get('/roles/'+ROLE)
    assert k.client(AUD), 'Provision employee management first'
    cfg={'clientId':NAME,'protocol':'openid-connect','enabled':True,'publicClient':False,'bearerOnly':False,'serviceAccountsEnabled':True,'standardFlowEnabled':False,'implicitFlowEnabled':False,'directAccessGrantsEnabled':False,'fullScopeAllowed':False,'clientAuthenticatorType':'client-secret','attributes':{'access.token.lifespan':'300'}}
    if not k.client(NAME): k.post('/clients',cfg)
    c=k.client(NAME); p='/clients/'+c['id']; k.put(p,dict(c,**cfg))
    for kind in ('default','optional'):
        for s in k.get(p+'/'+kind+'-client-scopes'):
            if kind!='default' or s['name']!='basic': k.call('DELETE',k.ROOT+p+'/'+kind+'-client-scopes/'+s['id'])
    for r in k.get(p+'/scope-mappings/realm'):
        if r['name']!=ROLE: k.call('DELETE',k.ROOT+p+'/scope-mappings/realm',[r])
    k.post(p+'/scope-mappings/realm',[role])
    k.ensure_mapper(p+'/protocol-mappers/models',k.aud(AUD))
    k.ensure_mapper(p+'/protocol-mappers/models',k.mapper('runtime-role','oidc-usermodel-realm-role-mapper',{'claim.name':'realm_access.roles','jsonType.label':'String','multivalued':'true','access.token.claim':'true','id.token.claim':'false','userinfo.token.claim':'false'}))
    u=k.get(p+'/service-account-user'); rp='/users/'+u['id']+'/role-mappings'
    for r in k.get(rp+'/realm'):
        if r['name']!=ROLE: k.call('DELETE',k.ROOT+rp+'/realm',[r])
    for m in k.get(rp).get('clientMappings',{}).values():
        if m.get('mappings'): k.call('DELETE',k.ROOT+rp+'/clients/'+m['id'],m['mappings'])
    k.post(rp+'/realm',[role])
    assert {r['name'] for r in k.get(rp+'/realm/composite')}=={ROLE}
    secret=k.get(p+'/client-secret')['value']
    t=k.claims(k.token(k.REALM,{'grant_type':'client_credentials','client_id':NAME,'client_secret':secret}))
    assert k.audiences(t)=={AUD} and t['azp']==NAME and set(t['realm_access']['roles'])=={ROLE}
    path=Path.home()/'.rollingstone';path.mkdir(mode=0o700,exist_ok=True)
    fd=os.open(path/'ai-employee-runtime.json',os.O_WRONLY|os.O_CREAT|os.O_TRUNC|os.O_NOFOLLOW,0o600);os.fchmod(fd,0o600)
    with os.fdopen(fd,'w') as f: json.dump({'issuer':t['iss'],'client_id':NAME,'client_secret':secret},f)
    print('PASS: execution-only credential; exact audience and role verified')
if __name__=='__main__': main()
