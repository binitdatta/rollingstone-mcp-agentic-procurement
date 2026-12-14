package com.rollingstone.platform.receiving;
import java.util.*;
import com.rollingstone.platform.core.ApiResponse;
import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.web.CorrelationFilter;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.bind.annotation.*;
@RestController @RequestMapping("/api/v1")
public class ReceivingController {
 private final ReceivingService service;
 public ReceivingController(ReceivingService service){this.service=service;}
 @GetMapping("/inbound-shipments")
 public ApiResponse<ReceivingRepository.PageDto> shipments(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.SHIPMENTS,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/inbound-shipment-lines")
 public ApiResponse<ReceivingRepository.PageDto> lines(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.LINES,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/open-inbound-lines")
 public ApiResponse<ReceivingRepository.PageDto> open_lines(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.OPEN_LINES,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/overdue-shipments")
 public ApiResponse<ReceivingRepository.PageDto> overdue(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.OVERDUE,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/asns")
 public ApiResponse<ReceivingRepository.PageDto> asns(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.ASNS,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/goods-receipts")
 public ApiResponse<ReceivingRepository.PageDto> receipts(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.RECEIPTS,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/goods-receipt-lines")
 public ApiResponse<ReceivingRepository.PageDto> receipt_lines(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.RECEIPT_LINES,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/quality-inspections")
 public ApiResponse<ReceivingRepository.PageDto> inspections(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.INSPECTIONS,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/quality-inspection-lines")
 public ApiResponse<ReceivingRepository.PageDto> inspection_lines(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.INSPECTION_LINES,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/discrepancies")
 public ApiResponse<ReceivingRepository.PageDto> discrepancies(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.DISCREPANCIES,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/open-discrepancies")
 public ApiResponse<ReceivingRepository.PageDto> open_discrepancies(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.OPEN_DISCREPANCIES,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/supplier-quality")
 public ApiResponse<ReceivingRepository.PageDto> supplier_quality(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.SUPPLIER_QUALITY,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/shipment-history")
 public ApiResponse<ReceivingRepository.PageDto> history(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.HISTORY,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/outstanding-quantities")
 public ApiResponse<ReceivingRepository.PageDto> outstanding(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.OUTSTANDING,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/receiving/outbox-status")
 public ApiResponse<ReceivingRepository.PageDto> outbox(@RequestParam Map<String,String> filters,@RequestParam(defaultValue="0") int page,@RequestParam(defaultValue="20") int size,HttpServletRequest req){return ApiResponse.ok(service.list(ReceivingQuery.OUTBOX,filters,page,size),CorrelationFilter.id(req));}
 @GetMapping("/inbound-shipments/{number}")
 public ApiResponse<Map<String,Object>> shipment(@PathVariable String number,HttpServletRequest req){var result=service.list(ReceivingQuery.SHIPMENTS,Map.of("shipmentNumber",number),0,1);if(result.items().isEmpty())throw new BusinessException(BusinessException.Kind.NOT_FOUND,"Shipment not found");return ApiResponse.ok(result.items().getFirst(),CorrelationFilter.id(req));}
}
