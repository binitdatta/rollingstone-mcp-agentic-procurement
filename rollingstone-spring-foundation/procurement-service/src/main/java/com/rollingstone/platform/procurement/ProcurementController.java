package com.rollingstone.platform.procurement;
import java.util.*;
import com.rollingstone.platform.core.ApiResponse;
import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.web.CorrelationFilter;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.bind.annotation.*;
@RestController @RequestMapping("/api/v1")
public class ProcurementController {
    private final ProcurementService service;
    public ProcurementController(ProcurementService service){this.service=service;}
    @GetMapping("/purchase-orders")
    public ApiResponse<ProcurementRepository.PageDto> orders(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.ORDERS,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/purchase-order-lines")
    public ApiResponse<ProcurementRepository.PageDto> lines(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.LINES,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/procurement/order-history")
    public ApiResponse<ProcurementRepository.PageDto> history(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.HISTORY,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/procurement/open-order-lines")
    public ApiResponse<ProcurementRepository.PageDto> open_lines(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.OPEN_LINES,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/procurement/budgets")
    public ApiResponse<ProcurementRepository.PageDto> budgets(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.BUDGETS,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/procurement/pending-approvals")
    public ApiResponse<ProcurementRepository.PageDto> pending(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.PENDING,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/procurement/approval-policies")
    public ApiResponse<ProcurementRepository.PageDto> policies(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.POLICIES,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/requisitions")
    public ApiResponse<ProcurementRepository.PageDto> requisitions(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.REQUISITIONS,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/requisition-lines")
    public ApiResponse<ProcurementRepository.PageDto> requisition_lines(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.REQUISITION_LINES,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/procurement/approval-requests")
    public ApiResponse<ProcurementRepository.PageDto> approval_requests(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.APPROVAL_REQUESTS,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/procurement/approval-history")
    public ApiResponse<ProcurementRepository.PageDto> approval_history(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.APPROVAL_HISTORY,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/procurement/outstanding-quantities")
    public ApiResponse<ProcurementRepository.PageDto> outstanding(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.OUTSTANDING,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/procurement/supplier-history")
    public ApiResponse<ProcurementRepository.PageDto> supplier_history(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.SUPPLIER_HISTORY,filters,page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/purchase-orders/{poNumber}")
    public ApiResponse<Map<String,Object>> order(@PathVariable String poNumber,HttpServletRequest req){
        var result=service.list(ProcurementQuery.ORDERS,Map.of("poNumber",poNumber),0,1);
        if(result.items().isEmpty()) throw new BusinessException(BusinessException.Kind.NOT_FOUND,"Purchase order not found");
        return ApiResponse.ok(result.items().getFirst(),CorrelationFilter.id(req));
    }
    @GetMapping("/purchase-orders/{number}/lines")
    public ApiResponse<ProcurementRepository.PageDto> nested_lines(@PathVariable String number,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.LINES,Map.of("poNumber",number),page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/purchase-orders/{number}/history")
    public ApiResponse<ProcurementRepository.PageDto> nested_history(@PathVariable String number,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.HISTORY,Map.of("poNumber",number),page,size),CorrelationFilter.id(req));
    }
    @GetMapping("/requisitions/{number}/lines")
    public ApiResponse<ProcurementRepository.PageDto> nested_requisition_lines(@PathVariable String number,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){
        return ApiResponse.ok(service.list(ProcurementQuery.REQUISITION_LINES,Map.of("requisitionNumber",number),page,size),CorrelationFilter.id(req));
    }
}
