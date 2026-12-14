-- RollingStone | Supplier Management | MySQL 8.0.16+
-- Run once on a new database. No destructive DROP statements.
CREATE DATABASE IF NOT EXISTS supplier_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE supplier_db;

CREATE TABLE supplier (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 supplier_code VARCHAR(32) NOT NULL UNIQUE,
 legal_name VARCHAR(160) NOT NULL,
 status ENUM('ACTIVE','ON_HOLD','INACTIVE','PENDING') NOT NULL DEFAULT 'PENDING',
 qualification_status ENUM('QUALIFIED','CONDITIONAL','UNQUALIFIED') NOT NULL DEFAULT 'UNQUALIFIED',
 risk_level ENUM('LOW','MEDIUM','HIGH') NOT NULL,
 tax_reference VARCHAR(64), website VARCHAR(255),
 payment_terms_days SMALLINT UNSIGNED NOT NULL DEFAULT 30,
 default_currency CHAR(3) NOT NULL DEFAULT 'USD',
 created_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 updated_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6) ON UPDATE CURRENT_TIMESTAMP(6),
 created_by VARCHAR(128) NOT NULL DEFAULT 'system', updated_by VARCHAR(128) NOT NULL DEFAULT 'system',
 version BIGINT NOT NULL DEFAULT 0,
 INDEX ix_supplier_status (status, qualification_status, risk_level)
) ENGINE=InnoDB;

CREATE TABLE supplier_address (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, supplier_id BIGINT UNSIGNED NOT NULL,
 address_type ENUM('HEADQUARTERS','SHIP_FROM','BILLING') NOT NULL,
 address_line1 VARCHAR(160) NOT NULL, address_line2 VARCHAR(160), city VARCHAR(100) NOT NULL,
 state_region VARCHAR(100), postal_code VARCHAR(20), country_code CHAR(2) NOT NULL,
 is_active BOOLEAN NOT NULL DEFAULT TRUE,
 FOREIGN KEY (supplier_id) REFERENCES supplier(id), INDEX ix_address_supplier (supplier_id,address_type)
) ENGINE=InnoDB;

CREATE TABLE supplier_contact (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, supplier_id BIGINT UNSIGNED NOT NULL,
 contact_type ENUM('SALES','OPERATIONS','QUALITY','FINANCE') NOT NULL,
 first_name VARCHAR(80) NOT NULL, last_name VARCHAR(80) NOT NULL,
 email VARCHAR(254) NOT NULL, phone VARCHAR(40), is_active BOOLEAN NOT NULL DEFAULT TRUE,
 FOREIGN KEY (supplier_id) REFERENCES supplier(id), UNIQUE (supplier_id,email)
) ENGINE=InnoDB;

-- product_sku is an external business identifier owned by inventory-service.
CREATE TABLE supplier_product (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, supplier_id BIGINT UNSIGNED NOT NULL,
 product_sku VARCHAR(40) NOT NULL, supplier_sku VARCHAR(64) NOT NULL,
 product_name VARCHAR(160) NOT NULL, category VARCHAR(80) NOT NULL,
 uom VARCHAR(12) NOT NULL DEFAULT 'EA', lead_time_days SMALLINT UNSIGNED NOT NULL,
 minimum_order_qty INT UNSIGNED NOT NULL DEFAULT 1, order_multiple INT UNSIGNED NOT NULL DEFAULT 1,
 monthly_capacity INT UNSIGNED NOT NULL, status ENUM('ACTIVE','SUSPENDED','DISCONTINUED') NOT NULL DEFAULT 'ACTIVE',
 FOREIGN KEY (supplier_id) REFERENCES supplier(id), UNIQUE (supplier_id,product_sku), UNIQUE (supplier_id,supplier_sku),
 UNIQUE (id,supplier_id), INDEX ix_product_sku (product_sku,status),
 CHECK (minimum_order_qty > 0 AND order_multiple > 0 AND monthly_capacity >= minimum_order_qty)
) ENGINE=InnoDB;

CREATE TABLE supplier_contract (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, supplier_id BIGINT UNSIGNED NOT NULL,
 contract_number VARCHAR(40) NOT NULL UNIQUE, title VARCHAR(180) NOT NULL,
 status ENUM('DRAFT','ACTIVE','EXPIRED','TERMINATED') NOT NULL,
 effective_from DATE NOT NULL, effective_to DATE NOT NULL, currency CHAR(3) NOT NULL,
 payment_terms_days SMALLINT UNSIGNED NOT NULL, incoterm VARCHAR(3) NOT NULL DEFAULT 'DAP',
 target_on_time_pct DECIMAL(5,2) NOT NULL DEFAULT 95, max_defect_pct DECIMAL(5,2) NOT NULL DEFAULT 2,
 contract_ceiling DECIMAL(16,2),
 FOREIGN KEY (supplier_id) REFERENCES supplier(id), UNIQUE (id,supplier_id),
 INDEX ix_contract_dates (supplier_id,status,effective_from,effective_to),
 CHECK (effective_to >= effective_from), CHECK (target_on_time_pct BETWEEN 0 AND 100),
 CHECK (max_defect_pct BETWEEN 0 AND 100), CHECK (contract_ceiling IS NULL OR contract_ceiling >= 0)
) ENGINE=InnoDB;

CREATE TABLE supplier_price (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, supplier_id BIGINT UNSIGNED NOT NULL,
 supplier_product_id BIGINT UNSIGNED NOT NULL, contract_id BIGINT UNSIGNED NOT NULL,
 min_quantity INT UNSIGNED NOT NULL, unit_price DECIMAL(14,4) NOT NULL,
 effective_from DATE NOT NULL, effective_to DATE NOT NULL,
 FOREIGN KEY (supplier_product_id,supplier_id) REFERENCES supplier_product(id,supplier_id),
 FOREIGN KEY (contract_id,supplier_id) REFERENCES supplier_contract(id,supplier_id),
 UNIQUE (supplier_product_id,contract_id,min_quantity,effective_from),
 INDEX ix_price_lookup (supplier_product_id,effective_from,effective_to,min_quantity),
 CHECK (min_quantity > 0 AND unit_price > 0 AND effective_to >= effective_from)
) ENGINE=InnoDB;

CREATE TABLE supplier_performance (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, supplier_id BIGINT UNSIGNED NOT NULL,
 period_start DATE NOT NULL, period_end DATE NOT NULL,
 shipments_due INT UNSIGNED NOT NULL, shipments_on_time INT UNSIGNED NOT NULL,
 units_inspected INT UNSIGNED NOT NULL, units_defective INT UNSIGNED NOT NULL,
 average_lead_time_days DECIMAL(7,2) NOT NULL,
 on_time_pct DECIMAL(5,2) GENERATED ALWAYS AS (100.0 * shipments_on_time / NULLIF(shipments_due,0)) STORED,
 defect_pct DECIMAL(5,2) GENERATED ALWAYS AS (100.0 * units_defective / NULLIF(units_inspected,0)) STORED,
 FOREIGN KEY (supplier_id) REFERENCES supplier(id), UNIQUE (supplier_id,period_start),
 CHECK (period_end >= period_start AND shipments_on_time <= shipments_due AND units_defective <= units_inspected),
 CHECK (average_lead_time_days >= 0)
) ENGINE=InnoDB;

CREATE TABLE supplier_status_history (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, supplier_id BIGINT UNSIGNED NOT NULL,
 previous_status ENUM('ACTIVE','ON_HOLD','INACTIVE','PENDING'),
 new_status ENUM('ACTIVE','ON_HOLD','INACTIVE','PENDING') NOT NULL,
 reason VARCHAR(500) NOT NULL, changed_by VARCHAR(128) NOT NULL,
 changed_at TIMESTAMP(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6), correlation_id VARCHAR(64),
 FOREIGN KEY (supplier_id) REFERENCES supplier(id), INDEX ix_status_history (supplier_id,changed_at)
) ENGINE=InnoDB;

CREATE VIEW v_current_supplier_offers AS
SELECT s.id AS supplier_id,s.supplier_code,s.legal_name,s.risk_level,p.product_sku,p.product_name,p.uom,
 p.lead_time_days,p.minimum_order_qty,p.order_multiple,p.monthly_capacity,c.contract_number,c.currency,
 c.effective_to AS contract_expiry,pr.min_quantity,pr.unit_price,pr.effective_to AS price_expiry
FROM supplier s JOIN supplier_product p ON p.supplier_id=s.id
JOIN supplier_price pr ON pr.supplier_product_id=p.id AND pr.supplier_id=s.id
JOIN supplier_contract c ON c.id=pr.contract_id AND c.supplier_id=s.id
WHERE s.status='ACTIVE' AND s.qualification_status='QUALIFIED' AND p.status='ACTIVE'
 AND c.status='ACTIVE' AND CURRENT_DATE BETWEEN c.effective_from AND c.effective_to
 AND CURRENT_DATE BETWEEN pr.effective_from AND pr.effective_to;

CREATE VIEW v_supplier_performance_summary AS
SELECT s.id AS supplier_id,s.supplier_code,s.legal_name,
 SUM(p.shipments_due) AS shipments_due,SUM(p.shipments_on_time) AS shipments_on_time,
 ROUND(100.0*SUM(p.shipments_on_time)/NULLIF(SUM(p.shipments_due),0),2) AS on_time_pct,
 SUM(p.units_inspected) AS units_inspected,SUM(p.units_defective) AS units_defective,
 ROUND(100.0*SUM(p.units_defective)/NULLIF(SUM(p.units_inspected),0),2) AS defect_pct
FROM supplier s JOIN supplier_performance p ON p.supplier_id=s.id
WHERE p.period_end >= CURRENT_DATE - INTERVAL 6 MONTH AND p.period_end < CURRENT_DATE
GROUP BY s.id,s.supplier_code,s.legal_name;
