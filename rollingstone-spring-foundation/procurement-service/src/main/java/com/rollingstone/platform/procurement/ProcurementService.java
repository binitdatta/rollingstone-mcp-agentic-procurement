package com.rollingstone.platform.procurement;
import java.util.*;
import com.rollingstone.platform.core.BusinessException;
import com.rollingstone.platform.observability.AuditLogger;
import com.rollingstone.platform.security.CurrentActor;
import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;
@Service @Transactional(readOnly=true)
public class ProcurementService {
    private final ProcurementRepository repository;
    public ProcurementService(ProcurementRepository repository){this.repository=repository;}
    @PreAuthorize("hasAuthority('ROLE_procurement.read')")
    public ProcurementRepository.PageDto list(ProcurementQuery query, Map<String,String> raw, int page,int size){
        if(page<0 || page>10000 || size<1 || size>100) invalid("Invalid page or size");
        var filters=new LinkedHashMap<String,String>();
        for(var entry:raw.entrySet()){
            if(Set.of("page","size").contains(entry.getKey())) continue;
            String key=entry.getKey().replaceAll("([A-Z])","_$1").toLowerCase(Locale.ROOT);
            String value=entry.getValue().strip();
            if(!query.filters.contains(key)) invalid("Unsupported filter: "+entry.getKey());
            if(value.isEmpty() || value.length()>100 || value.chars().anyMatch(Character::isISOControl)) invalid("Invalid filter value");
            filters.put(key,value);
        }
        var result=repository.list(query,filters,page,size);
        AuditLogger.event("procurement."+query.name().toLowerCase(Locale.ROOT),CurrentActor.subject(),query.name(),"SUCCESS");
        return result;
    }
    private static void invalid(String message){throw new BusinessException(BusinessException.Kind.INVALID,message);}
}
