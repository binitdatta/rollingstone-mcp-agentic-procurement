-- RollingStone MCP POC | Inventory Management | MySQL 8.0.16+
-- Run before inventory_seed_data.sql. No cross-schema foreign keys.
CREATE DATABASE IF NOT EXISTS inventory_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE inventory_db;
CREATE TABLE product_category (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, category_code VARCHAR(40) NOT NULL UNIQUE,
 category_name VARCHAR(100) NOT NULL UNIQUE
) ENGINE=InnoDB;
CREATE TABLE product (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, product_sku VARCHAR(40) NOT NULL UNIQUE,
 product_name VARCHAR(160) NOT NULL, category_id BIGINT NOT NULL, uom VARCHAR(12) NOT NULL,
 status ENUM('ACTIVE','INACTIVE') NOT NULL DEFAULT 'ACTIVE',
 created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
 FOREIGN KEY(category_id) REFERENCES product_category(id)
) ENGINE=InnoDB;
CREATE TABLE warehouse (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, warehouse_code VARCHAR(30) NOT NULL UNIQUE,
 warehouse_name VARCHAR(120) NOT NULL, city VARCHAR(80) NOT NULL, state_region VARCHAR(40) NOT NULL,
 country_code CHAR(2) NOT NULL DEFAULT 'US', time_zone VARCHAR(60) NOT NULL,
 status ENUM('ACTIVE','INACTIVE') NOT NULL DEFAULT 'ACTIVE'
) ENGINE=InnoDB;
CREATE TABLE inventory_balance (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, warehouse_id BIGINT NOT NULL, product_id BIGINT NOT NULL,
 on_hand_qty INT NOT NULL DEFAULT 0, reserved_qty INT NOT NULL DEFAULT 0, quarantined_qty INT NOT NULL DEFAULT 0,
 available_qty INT GENERATED ALWAYS AS (on_hand_qty-reserved_qty-quarantined_qty) STORED,
 version BIGINT NOT NULL DEFAULT 0, updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
 UNIQUE KEY uk_balance (warehouse_id,product_id), KEY ix_balance_product(product_id,warehouse_id),
 FOREIGN KEY(warehouse_id) REFERENCES warehouse(id), FOREIGN KEY(product_id) REFERENCES product(id),
 CHECK(on_hand_qty>=0 AND reserved_qty>=0 AND quarantined_qty>=0 AND reserved_qty+quarantined_qty<=on_hand_qty)
) ENGINE=InnoDB;
CREATE TABLE replenishment_policy (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, warehouse_id BIGINT NOT NULL, product_id BIGINT NOT NULL,
 safety_stock_qty INT NOT NULL, reorder_point_qty INT NOT NULL, target_stock_qty INT NOT NULL,
 order_multiple INT NOT NULL DEFAULT 1, planning_lead_days INT NOT NULL, review_period_days INT NOT NULL DEFAULT 1,
 enabled BOOLEAN NOT NULL DEFAULT TRUE,
 UNIQUE KEY uk_policy(warehouse_id,product_id), FOREIGN KEY(warehouse_id,product_id) REFERENCES inventory_balance(warehouse_id,product_id),
 CHECK(safety_stock_qty>=0 AND reorder_point_qty>=safety_stock_qty AND target_stock_qty>=reorder_point_qty AND order_multiple>0 AND planning_lead_days>0 AND review_period_days>0)
) ENGINE=InnoDB;
CREATE TABLE inventory_reservation (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, reservation_code VARCHAR(60) NOT NULL UNIQUE,
 warehouse_id BIGINT NOT NULL, product_id BIGINT NOT NULL, external_order_ref VARCHAR(60) NOT NULL,
 quantity INT NOT NULL, status ENUM('ACTIVE','RELEASED','FULFILLED','EXPIRED') NOT NULL,
 created_at DATETIME NOT NULL, expires_at DATETIME NOT NULL,
 FOREIGN KEY(warehouse_id,product_id) REFERENCES inventory_balance(warehouse_id,product_id),
 KEY ix_reservation_status(warehouse_id,product_id,status,expires_at), CHECK(quantity>0 AND expires_at>created_at)
) ENGINE=InnoDB;
CREATE TABLE inventory_transaction (
 id BIGINT PRIMARY KEY AUTO_INCREMENT, transaction_code VARCHAR(60) NOT NULL UNIQUE,
 warehouse_id BIGINT NOT NULL, product_id BIGINT NOT NULL,
 transaction_type ENUM('OPENING','RECEIPT','ISSUE','ADJUSTMENT','TRANSFER_IN','TRANSFER_OUT') NOT NULL,
 quantity_delta INT NOT NULL, balance_after INT NOT NULL, reference_type VARCHAR(30) NOT NULL,
 reference_code VARCHAR(80) NOT NULL, occurred_at DATETIME NOT NULL, actor_subject VARCHAR(128) NOT NULL,
 correlation_id VARCHAR(80) NOT NULL,
 FOREIGN KEY(warehouse_id,product_id) REFERENCES inventory_balance(warehouse_id,product_id),
 KEY ix_tx_history(warehouse_id,product_id,occurred_at,id), KEY ix_tx_correlation(correlation_id),
 CHECK(balance_after>=0 AND quantity_delta<>0),
 CHECK((transaction_type IN ('OPENING','RECEIPT','TRANSFER_IN') AND quantity_delta>0) OR (transaction_type IN ('ISSUE','TRANSFER_OUT') AND quantity_delta<0) OR transaction_type='ADJUSTMENT')
) ENGINE=InnoDB;
CREATE TABLE daily_product_demand (
 warehouse_id BIGINT NOT NULL, product_id BIGINT NOT NULL, demand_date DATE NOT NULL,
 requested_qty INT NOT NULL, fulfilled_qty INT NOT NULL,
 PRIMARY KEY(warehouse_id,product_id,demand_date), KEY ix_demand_date(demand_date,product_id),
 FOREIGN KEY(warehouse_id,product_id) REFERENCES inventory_balance(warehouse_id,product_id),
 CHECK(requested_qty>=0 AND fulfilled_qty>=0 AND fulfilled_qty<=requested_qty)
) ENGINE=InnoDB;
CREATE OR REPLACE VIEW v_inventory_availability AS
SELECT w.warehouse_code,p.product_sku,p.product_name,p.uom,b.on_hand_qty,b.reserved_qty,b.quarantined_qty,b.available_qty,b.updated_at
FROM inventory_balance b JOIN warehouse w ON w.id=b.warehouse_id JOIN product p ON p.id=b.product_id;
CREATE OR REPLACE VIEW v_product_demand_summary AS
SELECT warehouse_id,product_id,COUNT(*) AS observed_days,ROUND(AVG(requested_qty),2) AS avg_daily_demand,
 SUM(requested_qty) AS requested_qty,SUM(fulfilled_qty) AS fulfilled_qty
FROM daily_product_demand WHERE demand_date>=CURRENT_DATE-INTERVAL 30 DAY AND demand_date<CURRENT_DATE GROUP BY warehouse_id,product_id;
CREATE OR REPLACE VIEW v_replenishment_candidates AS
SELECT w.warehouse_code,p.product_sku,p.product_name,b.available_qty,r.safety_stock_qty,r.reorder_point_qty,r.target_stock_qty,
 d.avg_daily_demand,ROUND(b.available_qty/NULLIF(d.avg_daily_demand,0),2) AS days_of_cover,
 CASE WHEN b.available_qty<r.safety_stock_qty THEN 'CRITICAL' WHEN b.available_qty<=r.reorder_point_qty THEN 'REORDER' ELSE 'HEALTHY' END AS stock_status,
 CASE WHEN b.available_qty<=r.reorder_point_qty THEN CEILING(GREATEST(0,r.target_stock_qty-b.available_qty)/r.order_multiple)*r.order_multiple ELSE 0 END AS gross_replenishment_qty
FROM inventory_balance b JOIN replenishment_policy r ON r.warehouse_id=b.warehouse_id AND r.product_id=b.product_id
JOIN warehouse w ON w.id=b.warehouse_id JOIN product p ON p.id=b.product_id
LEFT JOIN v_product_demand_summary d ON d.warehouse_id=b.warehouse_id AND d.product_id=b.product_id
WHERE r.enabled=TRUE AND w.status='ACTIVE' AND p.status='ACTIVE';
-- Gross replenishment excludes open PO/inbound quantities: obtain those from procurement and receiving APIs before ordering.
-- Application must atomically update balances, reservations and ledger; enforce optimistic locking and idempotency.
