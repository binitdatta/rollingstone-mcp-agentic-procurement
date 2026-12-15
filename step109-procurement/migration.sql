-- Apply to the selected procurement database. Non-destructive, no fixtures.
CREATE TABLE IF NOT EXISTS procurement_sourcing_offer (
 offer_code VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin PRIMARY KEY,
 warehouse_code VARCHAR(30) NOT NULL, product_sku VARCHAR(40) NOT NULL,
 product_name VARCHAR(200) NOT NULL, uom VARCHAR(12) NOT NULL,
 supplier_code VARCHAR(30) NOT NULL, supplier_name VARCHAR(200) NOT NULL,
 supplier_sku VARCHAR(40) NOT NULL, contract_number VARCHAR(40) NOT NULL,
 currency CHAR(3) NOT NULL, unit_price DECIMAL(16,4) NOT NULL,
 minimum_qty INT UNSIGNED NOT NULL, order_multiple INT UNSIGNED NOT NULL,
 max_order_qty INT UNSIGNED NOT NULL, lead_days INT UNSIGNED NOT NULL,
 valid_from DATE NOT NULL, valid_to DATE NOT NULL, enabled BOOLEAN NOT NULL DEFAULT FALSE,
 approved_by VARCHAR(150) NOT NULL, evidence_ref VARCHAR(200) NOT NULL,
 version BIGINT NOT NULL DEFAULT 0,
 CHECK (unit_price>0 AND minimum_qty>0 AND order_multiple>0 AND max_order_qty>=minimum_qty),
 CHECK (valid_to>=valid_from)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS procurement_requisition_source (
 requisition_id BIGINT UNSIGNED PRIMARY KEY,
 offer_code VARCHAR(40) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 offer_hash CHAR(64) CHARACTER SET ascii NOT NULL,
 decision_reference VARCHAR(128) NOT NULL,
 FOREIGN KEY(requisition_id) REFERENCES purchase_requisition(id),
 FOREIGN KEY(offer_code) REFERENCES procurement_sourcing_offer(offer_code)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS procurement_write_guard (
 warehouse_code VARCHAR(30) NOT NULL, product_sku VARCHAR(40) NOT NULL,
 PRIMARY KEY(warehouse_code,product_sku)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS procurement_command (
 actor_subject VARCHAR(150) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 operation VARCHAR(20) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 idempotency_key VARCHAR(100) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
 request_hash CHAR(64) CHARACTER SET ascii NOT NULL,
 response_json JSON, correlation_id VARCHAR(80) NOT NULL,
 created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 PRIMARY KEY(actor_subject,operation,idempotency_key)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS procurement_transaction_audit (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 actor_subject VARCHAR(150) NOT NULL, authorized_client VARCHAR(100) NOT NULL,
 operation VARCHAR(20) NOT NULL, resource_ref VARCHAR(40) NOT NULL,
 previous_status VARCHAR(30), new_status VARCHAR(30) NOT NULL,
 correlation_id VARCHAR(80) NOT NULL, idempotency_key VARCHAR(100) NOT NULL,
 evidence JSON NOT NULL, created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
 INDEX(resource_ref,id), INDEX(correlation_id)
) ENGINE=InnoDB;
