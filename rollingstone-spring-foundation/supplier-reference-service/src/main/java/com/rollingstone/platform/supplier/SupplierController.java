package com.rollingstone.platform.supplier;

import com.rollingstone.platform.core.ApiResponse;
import com.rollingstone.platform.web.CorrelationFilter;
import jakarta.servlet.http.HttpServletRequest;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/v1/suppliers")
public class SupplierController {
    private final SupplierService service;

    public SupplierController(SupplierService service) {
        this.service = service;
    }

    @GetMapping
    public ApiResponse<SupplierService.PageDto> list(@RequestParam(defaultValue = "0") int page, @RequestParam(defaultValue = "20") int size, HttpServletRequest req) {
        return ApiResponse.ok(service.list(page, size), CorrelationFilter.id(req));
    }

    @GetMapping("/{code}")
    public ApiResponse<SupplierService.SupplierDto> find(@PathVariable String code, HttpServletRequest req) {
        return ApiResponse.ok(service.find(code), CorrelationFilter.id(req));
    }
}
