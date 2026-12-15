package com.rollingstone.platform.procurement.transaction;
import com.fasterxml.jackson.databind.JsonNode;
import com.rollingstone.platform.core.ApiResponse;
import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.web.CorrelationFilter;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.security.core.annotation.AuthenticationPrincipal;
import org.springframework.security.oauth2.jwt.Jwt;
import org.springframework.web.bind.annotation.*;
import java.util.*;

@RestController
@RequestMapping("/api/v1/procurement/approvals")
@ConditionalOnProperty(name={"rollingstone.procurement.transactions.enabled","rollingstone.procurement.approvals.enabled"},havingValue="true")
public class ProcurementApprovalController {
    private final ProcurementTransactionService service;
    public ProcurementApprovalController(ProcurementTransactionService service){this.service=service;}
    @GetMapping("/inbox")
    public ApiResponse<List<Map<String,Object>>> inbox(@AuthenticationPrincipal Jwt jwt,HttpServletRequest request){
        return ApiResponse.ok(service.approvalInbox(jwt),CorrelationFilter.id(request));
    }
    @PostMapping("/{id}/decision")
    public ApiResponse<Map<String,Object>> decide(@PathVariable long id,@RequestHeader("Idempotency-Key") String key,@RequestBody JsonNode body,@AuthenticationPrincipal Jwt jwt,HttpServletRequest request){
        Set<String> keys=new HashSet<>();body.fieldNames().forEachRemaining(keys::add);
        if(!body.isObject() || !keys.equals(Set.of("action","comment")) || !body.get("action").isTextual() || !body.get("comment").isTextual())
            throw new BusinessException(BusinessException.Kind.INVALID,"Only action and comment accepted");
        return ApiResponse.ok(service.decideApproval(jwt,id,key,body.get("action").asText(),body.get("comment").asText(),CorrelationFilter.id(request)),CorrelationFilter.id(request));
    }
}
