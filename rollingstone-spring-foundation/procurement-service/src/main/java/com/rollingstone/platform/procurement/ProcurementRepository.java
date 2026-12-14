package com.rollingstone.platform.procurement;

import java.time.LocalDate;
import java.util.*;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.core.namedparam.MapSqlParameterSource;
import org.springframework.stereotype.Repository;

@Repository
public class ProcurementRepository {
    private final NamedParameterJdbcTemplate jdbc;
    public ProcurementRepository(NamedParameterJdbcTemplate jdbc) { this.jdbc=jdbc; }

    public record PageDto(List<Map<String,Object>> items, int page, int size,
                          long totalElements, long totalPages) {}

    public PageDto list(ProcurementQuery query, Map<String,String> filters, int page, int size) {
        StringBuilder sql = new StringBuilder(" FROM (").append(query.sql).append(") q WHERE 1=1");
        var params = new MapSqlParameterSource();
        for(var entry:filters.entrySet()) {
            if(!query.filters.contains(entry.getKey())) throw new IllegalArgumentException("Unsupported filter");
            sql.append(" AND ").append(entry.getKey()).append("=:").append(entry.getKey());
            params.addValue(entry.getKey(),entry.getValue());
        }
        long count = Objects.requireNonNull(jdbc.queryForObject("SELECT COUNT(*)"+sql, params, Long.class));
        params.addValue("limit", size).addValue("offset", (long)page*size);
        var items = jdbc.query("SELECT *"+sql+" ORDER BY "+query.order+" LIMIT :limit OFFSET :offset", params, (rs, rowNum) -> {
            var item = new LinkedHashMap<String,Object>();
            var meta = rs.getMetaData();
            for (int i=1;i<=meta.getColumnCount();i++) {
                Object value=rs.getObject(i);
                if (value instanceof java.sql.Date date) value=date.toLocalDate();
                else if (value instanceof java.sql.Timestamp timestamp) value=timestamp.toLocalDateTime();
                item.put(camel(meta.getColumnLabel(i)),value);
            }
            return (Map<String,Object>) item;
        });
        return new PageDto(items,page,size,count,count/size+(count%size==0?0:1));
    }
    static String camel(String label) {
        String[] parts=label.toLowerCase(Locale.ROOT).split("_");
        StringBuilder result=new StringBuilder(parts[0]);
        for(int i=1;i<parts.length;i++) if(!parts[i].isEmpty()) result.append(Character.toUpperCase(parts[i].charAt(0))).append(parts[i].substring(1));
        return result.toString();
    }
}
