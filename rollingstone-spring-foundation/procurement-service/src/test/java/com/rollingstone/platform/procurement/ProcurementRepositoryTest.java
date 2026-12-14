package com.rollingstone.platform.procurement;
import java.util.Map;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.datasource.embedded.EmbeddedDatabaseBuilder;
import org.springframework.jdbc.datasource.embedded.EmbeddedDatabaseType;
import static org.junit.jupiter.api.Assertions.*;
class ProcurementRepositoryTest {
 @Test void outstandingAggregationAndFiltering(){
   var db=new EmbeddedDatabaseBuilder().generateUniqueName(true).setType(EmbeddedDatabaseType.H2).build();
   try {
    var jdbc=new JdbcTemplate(db);
    jdbc.execute("CREATE TABLE v_open_purchase_order_lines (warehouse_code VARCHAR(30),product_sku VARCHAR(40),po_number VARCHAR(40),outstanding_qty INT,delivery_status VARCHAR(20))");
    jdbc.execute("INSERT INTO v_open_purchase_order_lines VALUES ('W1','P1','PO1',10,'EXPECTED'),('W1','P1','PO2',5,'OVERDUE'),('W2','P1','PO3',8,'EXPECTED')");
    var repo=new ProcurementRepository(new NamedParameterJdbcTemplate(db));
    var result=repo.list(ProcurementQuery.OUTSTANDING,Map.of("warehouse_code","W1"),0,20);
    assertEquals(1,result.totalElements());
    assertEquals(15,((Number)result.items().getFirst().get("outstandingQty")).intValue());
    assertEquals(5,((Number)result.items().getFirst().get("overdueQty")).intValue());
    assertEquals(0,repo.list(ProcurementQuery.OUTSTANDING,Map.of("warehouse_code","W1' OR '1'='1"),0,20).totalElements());
   } finally {db.shutdown();}
 }
}
