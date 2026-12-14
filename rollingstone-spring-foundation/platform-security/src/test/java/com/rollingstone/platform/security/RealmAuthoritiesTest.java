package com.rollingstone.platform.security;

import org.junit.jupiter.api.Test;import org.springframework.security.oauth2.jwt.Jwt;import java.util.*;
import static org.assertj.core.api.Assertions.assertThat;
class RealmAuthoritiesTest {
 @Test void mapsRealmRolesAndScopes(){var jwt=Jwt.withTokenValue("test").header("alg","RS256").subject("alex").claim("realm_access",Map.of("roles",List.of("supplier.read"))).claim("scope","openid").build();assertThat(new RealmAuthorities().convert(jwt)).extracting(a->a.getAuthority()).containsExactlyInAnyOrder("ROLE_supplier.read","SCOPE_openid");}
 @Test void missingOrMalformedRolesGrantNothing(){var jwt=Jwt.withTokenValue("test").header("alg","RS256").subject("alex").claim("realm_access",Map.of("roles","supplier.read")).build();assertThat(new RealmAuthorities().convert(jwt)).isEmpty();}
}
