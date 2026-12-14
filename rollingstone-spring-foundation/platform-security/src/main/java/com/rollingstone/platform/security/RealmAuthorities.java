package com.rollingstone.platform.security;

import java.util.*; import org.springframework.core.convert.converter.Converter;
import org.springframework.security.core.GrantedAuthority; import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.oauth2.jwt.Jwt; import org.springframework.security.oauth2.server.resource.authentication.JwtGrantedAuthoritiesConverter;
public class RealmAuthorities implements Converter<Jwt,Collection<GrantedAuthority>> {
 public Collection<GrantedAuthority> convert(Jwt jwt){
  Set<GrantedAuthority> out=new LinkedHashSet<>(new JwtGrantedAuthoritiesConverter().convert(jwt));
  Object realm=jwt.getClaims().get("realm_access");
  if(realm instanceof Map<?,?> map && map.get("roles") instanceof Collection<?> roles)
   for(Object role:roles)if(role instanceof String s && !s.isBlank())out.add(new SimpleGrantedAuthority("ROLE_"+s));
  return out;
 }
}
