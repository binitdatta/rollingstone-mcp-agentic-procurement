package com.rollingstone.platform.procurement.transaction;

import com.fasterxml.jackson.databind.JsonNode;
import com.rollingstone.platform.core.ApiResponse;
import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.web.CorrelationFilter;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;
import java.time.LocalDate;
import java.util.HashSet;
import java.util.Set;
import java.util.Map;

@RestController
@RequestMapping("/api/v1/procurement/transactions")
@ConditionalOnProperty(name="rollingstone.procurement.transactions.enabled", havingValue="true")
public class ProcurementTransactionController {
    private final ProcurementTransactionService service;
    public ProcurementTransactionController(ProcurementTransactionService service) { this.service=service; }
    @PostMapping("/requisitions")
    @PreAuthorize("hasAuthority('ROLE_procurement.draft')")
    public ApiResponse<Map<String,Object>> draft(@RequestHeader("Idempotency-Key") String key,
              @RequestBody JsonNode body, @AuthenticationPrincipal Jwt jwt, HttpServletRequest request) {
        ProcurementTransactionService.Draft input;
        try {
            Set<String> keys = new HashSet<>(); body.fieldNames().forEachRemaining(keys::add);
            if (!body.isObject() || !keys.equals(Set.of("offerCode","quantity","requiredBy","justification","decisionReference")) ||
                !body.get("quantity").isIntegralNumber() || !body.get("quantity").canConvertToInt())
                throw new IllegalArgumentException("Expected exact draft fields; price and actor are server controlled");
            for (String field : Set.of("offerCode","requiredBy","justification","decisionReference"))
                if (!body.get(field).isTextual()) throw new IllegalArgumentException("Expected text fields");
            input = new ProcurementTransactionService.Draft(ProcurementRules.code(body.get("offerCode").asText(),40),
                body.get("quantity").intValue(),LocalDate.parse(body.get("requiredBy").asText()),
                ProcurementRules.text(body.get("justification").asText(),1000),
                ProcurementRules.code(body.get("decisionReference").asText(),128));
        } catch (RuntimeException ex) {
            throw new BusinessException(BusinessException.Kind.INVALID,"Invalid draft: exact fields, ISO date, integer quantity and valid identifiers required");
        }
        return ApiResponse.ok(service.draft(jwt,key,input,CorrelationFilter.id(request)),CorrelationFilter.id(request));
    }
    @PostMapping("/requisitions/{number}/submit")
    @PreAuthorize("hasAuthority('ROLE_procurement.submit')")
    public ApiResponse<Map<String,Object>> submit(@PathVariable String number,@RequestHeader("Idempotency-Key") String key,
              @AuthenticationPrincipal Jwt jwt,HttpServletRequest request) {
        return ApiResponse.ok(service.submit(jwt,key,number,CorrelationFilter.id(request)),CorrelationFilter.id(request));
    }
    @PostMapping("/requisitions/{number}/cancel")
    @PreAuthorize("hasAuthority('ROLE_procurement.submit')")
    public ApiResponse<Map<String,Object>> cancel(@PathVariable String number,@RequestHeader("Idempotency-Key") String key,
              @AuthenticationPrincipal Jwt jwt,HttpServletRequest request) {
        return ApiResponse.ok(service.cancel(jwt,key,number,CorrelationFilter.id(request)),CorrelationFilter.id(request));
    }
}
