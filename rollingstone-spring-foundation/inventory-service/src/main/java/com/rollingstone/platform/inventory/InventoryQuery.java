package com.rollingstone.platform.inventory;

/**
 * Fixed query catalog: no client-supplied SQL identifiers.
 */
enum InventoryQuery {
    PRODUCTS("SELECT p.product_sku, p.product_name, c.category_code, c.category_name, p.uom, p.status, p.created_at FROM product p JOIN product_category c ON c.id=p.category_id", "product_sku", false, true, false),
    WAREHOUSES("SELECT warehouse_code, warehouse_name, city, state_region, country_code, time_zone, status FROM warehouse", "warehouse_code", true, false, false),
    BALANCES("SELECT w.warehouse_code, p.product_sku, p.product_name, p.uom, b.on_hand_qty, b.reserved_qty, b.quarantined_qty, b.available_qty, b.version, b.updated_at FROM inventory_balance b JOIN warehouse w ON w.id=b.warehouse_id JOIN product p ON p.id=b.product_id", "warehouse_code, product_sku", true, true, false),
    AVAILABILITY("SELECT warehouse_code, product_sku, product_name, uom, on_hand_qty, reserved_qty, quarantined_qty, available_qty, updated_at FROM v_inventory_availability", "warehouse_code, product_sku", true, true, false),
    RESERVATIONS("SELECT r.reservation_code, w.warehouse_code, p.product_sku, r.external_order_ref, r.quantity, r.status, r.created_at, r.expires_at FROM inventory_reservation r JOIN warehouse w ON w.id=r.warehouse_id JOIN product p ON p.id=r.product_id", "created_at DESC, reservation_code", true, true, false),
    TRANSACTIONS("SELECT t.transaction_code, w.warehouse_code, p.product_sku, t.transaction_type, t.quantity_delta, t.balance_after, t.reference_type, t.reference_code, t.occurred_at, t.actor_subject, t.correlation_id FROM inventory_transaction t JOIN warehouse w ON w.id=t.warehouse_id JOIN product p ON p.id=t.product_id", "occurred_at DESC, transaction_code", true, true, true),
    DEMAND("SELECT w.warehouse_code, p.product_sku, d.demand_date, d.requested_qty, d.fulfilled_qty FROM daily_product_demand d JOIN warehouse w ON w.id=d.warehouse_id JOIN product p ON p.id=d.product_id", "demand_date DESC, warehouse_code, product_sku", true, true, true),
    DEMAND_SUMMARY("SELECT w.warehouse_code, p.product_sku, d.observed_days, d.avg_daily_demand, d.requested_qty, d.fulfilled_qty FROM v_product_demand_summary d JOIN warehouse w ON w.id=d.warehouse_id JOIN product p ON p.id=d.product_id", "warehouse_code, product_sku", true, true, false),
    POLICIES("SELECT w.warehouse_code, p.product_sku, r.safety_stock_qty, r.reorder_point_qty, r.target_stock_qty, r.order_multiple, r.planning_lead_days, r.review_period_days, r.enabled FROM replenishment_policy r JOIN warehouse w ON w.id=r.warehouse_id JOIN product p ON p.id=r.product_id", "warehouse_code, product_sku", true, true, false),
    CANDIDATES("SELECT warehouse_code, product_sku, product_name, available_qty, safety_stock_qty, reorder_point_qty, target_stock_qty, avg_daily_demand, days_of_cover, stock_status, gross_replenishment_qty FROM v_replenishment_candidates WHERE stock_status IN ('CRITICAL','REORDER')", "CASE WHEN stock_status='CRITICAL' THEN 0 ELSE 1 END, warehouse_code, product_sku", true, true, false);
    final String sql, order;
    final boolean warehouse, product, dates;

    InventoryQuery(String sql, String order, boolean warehouse, boolean product, boolean dates) {
        this.sql = sql;
        this.order = order;
        this.warehouse = warehouse;
        this.product = product;
        this.dates = dates;
    }
}
