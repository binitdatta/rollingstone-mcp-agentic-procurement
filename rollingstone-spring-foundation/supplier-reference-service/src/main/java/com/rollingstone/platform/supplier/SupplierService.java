package com.rollingstone.platform.supplier;

import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.observability.AuditLogger;
import com.rollingstone.platform.security.CurrentActor;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.data.domain.*;

@Service
@Transactional(readOnly = true)
public class SupplierService {
    private final SupplierRepository repository;

    public SupplierService(SupplierRepository repository) {
        this.repository = repository;
    }

    public record SupplierDto(String supplierCode, String legalName, String status, String qualificationStatus,
                              String riskLevel) {
        static SupplierDto from(Supplier s) {
            return new SupplierDto(s.getSupplierCode(), s.getLegalName(), s.getStatus(), s.getQualificationStatus(), s.getRiskLevel());
        }
    }

    public record PageDto(java.util.List<SupplierDto> items, int page, int size, long totalElements, int totalPages) {
    }

    @PreAuthorize("hasAuthority('ROLE_supplier.read')")
    public SupplierDto find(String code) {
        var s = repository.findBySupplierCode(code).orElseThrow(() -> new BusinessException(BusinessException.Kind.NOT_FOUND, "Supplier not found"));
        AuditLogger.event("supplier.read", CurrentActor.subject(), code, "SUCCESS");
        return SupplierDto.from(s);
    }

    @PreAuthorize("hasAuthority('ROLE_supplier.read')")
    public PageDto list(int page, int size) {
        if (page < 0 || size < 1 || size > 100 || page > 10000)
            throw new BusinessException(BusinessException.Kind.INVALID, "Invalid page or size");
        var result = repository.findAll(PageRequest.of(page, size, Sort.by("supplierCode")));
        AuditLogger.event("supplier.list", CurrentActor.subject(), "supplier", "SUCCESS");
        return new PageDto(result.map(SupplierDto::from).getContent(), page, size, result.getTotalElements(), result.getTotalPages());
    }
}
