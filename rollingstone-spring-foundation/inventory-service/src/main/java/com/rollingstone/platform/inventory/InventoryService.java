package com.rollingstone.platform.inventory;

import java.time.LocalDate;
import java.util.Locale;
import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.observability.AuditLogger;
import com.rollingstone.platform.security.CurrentActor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

@Service
@Transactional(readOnly=true)
public class InventoryService {
    private final InventoryRepository repository;
    public InventoryService(InventoryRepository repository) { this.repository=repository; }

    @PreAuthorize("hasAuthority('ROLE_inventory.read')")
    public InventoryRepository.PageDto list(InventoryQuery query, String warehouseCode, String productSku,
                                            LocalDate from, LocalDate to, int page, int size) {
        if (page<0 || page>10000 || size<1 || size>100) invalid("Invalid page or size");
        warehouseCode=filter(warehouseCode,30,"warehouseCode");
        productSku=filter(productSku,40,"productSku");
        if ((!query.warehouse && warehouseCode!=null) || (!query.product && productSku!=null)) invalid("Filter not supported for this endpoint");
        if (!query.dates && (from!=null || to!=null)) invalid("Date filters not supported for this endpoint");
        if ((from!=null && (from.getYear()<1000 || from.getYear()>9998)) || (to!=null && (to.getYear()<1000 || to.getYear()>9998))) invalid("Date outside supported range");
        if (from!=null && to!=null && from.isAfter(to)) invalid("from must not be after to");
        var result=repository.list(query,warehouseCode,productSku,from,to,page,size);
        AuditLogger.event("inventory."+query.name().toLowerCase(Locale.ROOT),CurrentActor.subject(),query.name(),"SUCCESS");
        return result;
    }
    private static String filter(String value,int max,String name) {
        if(value==null) return null;
        value=value.strip();
        if(value.isEmpty() || value.length()>max || value.chars().anyMatch(Character::isISOControl)) invalid("Invalid "+name);
        return value;
    }
    private static void invalid(String message) { throw new BusinessException(BusinessException.Kind.INVALID,message); }
}
