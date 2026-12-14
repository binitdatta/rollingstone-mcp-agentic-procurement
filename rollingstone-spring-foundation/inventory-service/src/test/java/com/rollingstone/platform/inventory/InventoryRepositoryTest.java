package com.rollingstone.platform.inventory;
import org.junit.jupiter.api.Test;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.namedparam.NamedParameterJdbcTemplate;
import org.springframework.jdbc.datasource.embedded.EmbeddedDatabaseBuilder;
import org.springframework.jdbc.datasource.embedded.EmbeddedDatabaseType;
import static org.junit.jupiter.api.Assertions.*;
class InventoryRepositoryTest {
    @Test void candidateFilteringAndPagination() {
        var db=new EmbeddedDatabaseBuilder().generateUniqueName(true).setType(EmbeddedDatabaseType.H2).build();
        try {
            var jdbc=new JdbcTemplate(db);
            jdbc.execute("CREATE TABLE v_replenishment_candidates (warehouse_code VARCHAR(30), product_sku VARCHAR(40), product_name VARCHAR(160), available_qty INT, safety_stock_qty INT, reorder_point_qty INT, target_stock_qty INT, avg_daily_demand DECIMAL(10,2), days_of_cover DECIMAL(10,2), stock_status VARCHAR(20), gross_replenishment_qty INT)");
            jdbc.execute("INSERT INTO v_replenishment_candidates VALUES ('W1','P1','One',1,2,5,10,NULL,NULL,'CRITICAL',9),('W1','P2','Two',4,2,5,10,2,2,'REORDER',6),('W1','P3','Three',9,2,5,10,2,4.5,'HEALTHY',0),('W2','P1','One',1,2,5,10,1,1,'CRITICAL',9)");
            var repo=new InventoryRepository(new NamedParameterJdbcTemplate(db));
            var page=repo.list(InventoryQuery.CANDIDATES,"W1",null,null,null,0,1);
            assertEquals(2,page.totalElements()); assertEquals(2,page.totalPages());
            assertEquals("P1",page.items().getFirst().get("productSku")); assertNull(page.items().getFirst().get("daysOfCover"));
            assertEquals("P2",repo.list(InventoryQuery.CANDIDATES,"W1",null,null,null,1,1).items().getFirst().get("productSku"));
            assertEquals(0,repo.list(InventoryQuery.CANDIDATES,"W1' OR '1'='1",null,null,null,0,20).totalElements());
        } finally { db.shutdown(); }
    }
}
