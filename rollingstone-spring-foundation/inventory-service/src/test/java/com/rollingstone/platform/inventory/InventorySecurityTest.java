package com.rollingstone.platform.inventory;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.autoconfigure.web.servlet.AutoConfigureMockMvc;
import org.springframework.test.context.bean.override.mockito.MockitoBean;
import org.springframework.test.web.servlet.MockMvc;
import org.springframework.security.oauth2.jwt.JwtDecoder;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import static org.mockito.Mockito.*;
import static org.springframework.security.test.web.servlet.request.SecurityMockMvcRequestPostProcessors.jwt;
import static org.springframework.test.web.servlet.request.MockMvcRequestBuilders.get;
import static org.springframework.test.web.servlet.result.MockMvcResultMatchers.*;
@SpringBootTest(properties={"spring.datasource.url=jdbc:h2:mem:inventory_security;DB_CLOSE_DELAY=-1","spring.datasource.username=sa","spring.datasource.password=","spring.jpa.hibernate.ddl-auto=none","management.tracing.enabled=false"})
@AutoConfigureMockMvc
class InventorySecurityTest {
    @Autowired MockMvc mvc;
    @MockitoBean JwtDecoder decoder;
    @MockitoBean InventoryRepository repository;
    @Test void anonymousDenied() throws Exception { mvc.perform(get("/api/v1/products")).andExpect(status().isUnauthorized()).andExpect(header().exists("X-Correlation-ID")); verifyNoInteractions(repository); }
    @Test void wrongRoleDenied() throws Exception { mvc.perform(get("/api/v1/products").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_supplier.read")))).andExpect(status().isForbidden()); verifyNoInteractions(repository); }
    @Test void authorizedList() throws Exception {
        when(repository.list(InventoryQuery.PRODUCTS,null,null,null,null,0,20)).thenReturn(new InventoryRepository.PageDto(List.of(),0,20,0,0));
        mvc.perform(get("/api/v1/products").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_inventory.read")))).andExpect(status().isOk()).andExpect(jsonPath("$.data.totalElements").value(0));
    }
    @Test void invalidPage() throws Exception { mvc.perform(get("/api/v1/products?size=101").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_inventory.read")))).andExpect(status().isBadRequest()); verifyNoInteractions(repository); }
    @Test void unsupportedFilter() throws Exception { mvc.perform(get("/api/v1/products?warehouseCode=W1").with(jwt().authorities(new SimpleGrantedAuthority("ROLE_inventory.read")))).andExpect(status().isBadRequest()); verifyNoInteractions(repository); }
}
