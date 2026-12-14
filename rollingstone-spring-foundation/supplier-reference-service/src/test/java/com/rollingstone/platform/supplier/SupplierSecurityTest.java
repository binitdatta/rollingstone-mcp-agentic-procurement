package com.rollingstone.platform.supplier;

import org.junit.jupiter.api.Test;import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.test.context.bean.override.mockito.MockitoBean;import org.springframework.test.web.servlet.MockMvc;
import org.springframework.security.oauth2.jwt.JwtDecoder;import org.springframework.security.core.authority.SimpleGrantedAuthority;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
@SpringBootTest(properties={"spring.datasource.url=jdbc:h2:mem:tests;DB_CLOSE_DELAY=-1","spring.datasource.username=sa","spring.datasource.password=","spring.jpa.hibernate.ddl-auto=create-drop","management.tracing.enabled=false"}) @AutoConfigureMockMvc
class SupplierSecurityTest {
 @Autowired MockMvc mvc; @MockitoBean JwtDecoder decoder;
 @Test void anonymousDenied()throws Exception{mvc.perform(get("/api/v1/suppliers")).andExpect(status().isUnauthorized()).andExpect(header().exists("X-Correlation-ID"));}
 @Test void missingRoleDenied()throws Exception{mvc.perform(get("/api/v1/suppliers").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_inventory.read")))).andExpect(status().isForbidden());}
 @Test void authorizedList()throws Exception{mvc.perform(get("/api/v1/suppliers").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_supplier.read")))).andExpect(status().isOk()).andExpect(jsonPath("$.data.totalElements").value(0));}
 @Test void invalidPage()throws Exception{mvc.perform(get("/api/v1/suppliers?size=101").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_supplier.read")))).andExpect(status().isBadRequest());}
}
