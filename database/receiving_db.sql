-- RollingStone MCP | MySQL 8.0.16+ | independent domain ownership
CREATE DATABASE IF NOT EXISTS receiving_db CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE receiving_db;
-- External PO and SKU identifiers are validated through secured APIs.
CREATE TABLE inbound_shipment (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, shipment_number VARCHAR(40) NOT NULL UNIQUE,
 po_number VARCHAR(40) NOT NULL, supplier_code VARCHAR(30) NOT NULL, warehouse_code VARCHAR(30) NOT NULL,
 carrier VARCHAR(100), tracking_number VARCHAR(80), expected_arrival DATE NOT NULL,
 status ENUM('EXPECTED','IN_TRANSIT','PARTIALLY_RECEIVED','RECEIVED','CANCELLED') NOT NULL,
 created_at DATETIME NOT NULL, version BIGINT NOT NULL DEFAULT 0,
 INDEX (po_number), INDEX (warehouse_code,status,expected_arrival)
) ENGINE=InnoDB;
CREATE TABLE inbound_shipment_line (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, shipment_id BIGINT UNSIGNED NOT NULL,
 po_line_number INT UNSIGNED NOT NULL, product_sku VARCHAR(40) NOT NULL, uom VARCHAR(12) NOT NULL,
 expected_qty INT UNSIGNED NOT NULL, UNIQUE(shipment_id,po_line_number), UNIQUE(id,shipment_id),
 FOREIGN KEY(shipment_id) REFERENCES inbound_shipment(id), CHECK(expected_qty>0)
) ENGINE=InnoDB;
CREATE TABLE advance_shipment_notice (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, shipment_id BIGINT UNSIGNED NOT NULL UNIQUE,
 asn_number VARCHAR(40) NOT NULL UNIQUE, notified_at DATETIME NOT NULL,
 source_system VARCHAR(50) NOT NULL, payload JSON NOT NULL,
 FOREIGN KEY(shipment_id) REFERENCES inbound_shipment(id)
) ENGINE=InnoDB;
CREATE TABLE goods_receipt (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, shipment_id BIGINT UNSIGNED NOT NULL,
 receipt_number VARCHAR(40) NOT NULL UNIQUE, received_at DATETIME NOT NULL,
 received_by VARCHAR(150) NOT NULL, correlation_id VARCHAR(80) NOT NULL,
 idempotency_key VARCHAR(100) NOT NULL UNIQUE, UNIQUE(id,shipment_id),
 FOREIGN KEY(shipment_id) REFERENCES inbound_shipment(id)
) ENGINE=InnoDB;
CREATE TABLE goods_receipt_line (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, receipt_id BIGINT UNSIGNED NOT NULL,
 shipment_id BIGINT UNSIGNED NOT NULL, shipment_line_id BIGINT UNSIGNED NOT NULL,
 received_qty INT UNSIGNED NOT NULL, accepted_qty INT UNSIGNED NOT NULL,
 rejected_qty INT UNSIGNED NOT NULL, quarantined_qty INT UNSIGNED NOT NULL DEFAULT 0,
 UNIQUE(receipt_id,shipment_line_id), UNIQUE(id,receipt_id),
 FOREIGN KEY(receipt_id,shipment_id) REFERENCES goods_receipt(id,shipment_id),
 FOREIGN KEY(shipment_line_id,shipment_id) REFERENCES inbound_shipment_line(id,shipment_id),
 CHECK(received_qty>0 AND received_qty=accepted_qty+rejected_qty+quarantined_qty)
) ENGINE=InnoDB;
CREATE TABLE quality_inspection (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, receipt_id BIGINT UNSIGNED NOT NULL,
 inspection_number VARCHAR(40) NOT NULL UNIQUE, inspected_by VARCHAR(150) NOT NULL,
 inspected_at DATETIME NOT NULL, status ENUM('PASS','FAIL','HOLD') NOT NULL,
 UNIQUE(id,receipt_id), FOREIGN KEY(receipt_id) REFERENCES goods_receipt(id)
) ENGINE=InnoDB;
CREATE TABLE quality_inspection_line (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, inspection_id BIGINT UNSIGNED NOT NULL,
 receipt_id BIGINT UNSIGNED NOT NULL, receipt_line_id BIGINT UNSIGNED NOT NULL,
 inspected_qty INT UNSIGNED NOT NULL, defective_qty INT UNSIGNED NOT NULL,
 notes VARCHAR(500), UNIQUE(inspection_id,receipt_line_id),
 FOREIGN KEY(inspection_id,receipt_id) REFERENCES quality_inspection(id,receipt_id),
 FOREIGN KEY(receipt_line_id,receipt_id) REFERENCES goods_receipt_line(id,receipt_id),
 CHECK(inspected_qty>0 AND defective_qty<=inspected_qty)
) ENGINE=InnoDB;
CREATE TABLE receiving_discrepancy (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, shipment_line_id BIGINT UNSIGNED NOT NULL,
 discrepancy_number VARCHAR(40) NOT NULL UNIQUE,
 discrepancy_type ENUM('SHORT','EXCESS','DAMAGED','QUALITY','LATE') NOT NULL,
 affected_qty INT UNSIGNED NOT NULL, status ENUM('OPEN','INVESTIGATING','RESOLVED') NOT NULL,
 description VARCHAR(500) NOT NULL, detected_at DATETIME NOT NULL, resolved_at DATETIME,
 FOREIGN KEY(shipment_line_id) REFERENCES inbound_shipment_line(id),
 CHECK(affected_qty>0), CHECK((status='RESOLVED')=(resolved_at IS NOT NULL)), INDEX(status,detected_at)
) ENGINE=InnoDB;
CREATE TABLE shipment_status_history (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, shipment_id BIGINT UNSIGNED NOT NULL,
 previous_status VARCHAR(30), new_status VARCHAR(30) NOT NULL, changed_at DATETIME NOT NULL,
 changed_by VARCHAR(150) NOT NULL, correlation_id VARCHAR(80) NOT NULL,
 FOREIGN KEY(shipment_id) REFERENCES inbound_shipment(id), INDEX(shipment_id,changed_at)
) ENGINE=InnoDB;
CREATE TABLE receiving_event_outbox (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY, event_id VARCHAR(80) NOT NULL UNIQUE,
 receipt_id BIGINT UNSIGNED NOT NULL, event_type VARCHAR(80) NOT NULL, payload JSON NOT NULL,
 created_at DATETIME NOT NULL, published_at DATETIME, attempts INT UNSIGNED NOT NULL DEFAULT 0,
 status ENUM('PENDING','PUBLISHED','FAILED') NOT NULL, correlation_id VARCHAR(80) NOT NULL,
 FOREIGN KEY(receipt_id) REFERENCES goods_receipt(id), INDEX(status,created_at),
 CHECK((status='PUBLISHED')=(published_at IS NOT NULL))
) ENGINE=InnoDB;
CREATE VIEW v_inbound_shipment_lines AS
 SELECT s.shipment_number,s.po_number,s.supplier_code,s.warehouse_code,s.status,s.expected_arrival,
 l.po_line_number,l.product_sku,l.expected_qty,COALESCE(x.accepted_qty,0) accepted_qty,
 COALESCE(x.received_qty,0) received_qty,
 GREATEST(0,CAST(l.expected_qty AS SIGNED)-COALESCE(x.accepted_qty,0)) outstanding_qty
 FROM inbound_shipment s JOIN inbound_shipment_line l ON l.shipment_id=s.id
 LEFT JOIN (SELECT shipment_line_id,SUM(accepted_qty) accepted_qty,SUM(received_qty) received_qty FROM goods_receipt_line GROUP BY shipment_line_id) x ON x.shipment_line_id=l.id;
CREATE VIEW v_overdue_shipments AS SELECT * FROM v_inbound_shipment_lines WHERE expected_arrival<CURRENT_DATE AND status IN ('EXPECTED','IN_TRANSIT','PARTIALLY_RECEIVED') AND outstanding_qty>0;
CREATE VIEW v_open_receiving_discrepancies AS SELECT d.*,s.po_number,s.supplier_code,s.warehouse_code,l.product_sku FROM receiving_discrepancy d JOIN inbound_shipment_line l ON l.id=d.shipment_line_id JOIN inbound_shipment s ON s.id=l.shipment_id WHERE d.status<>'RESOLVED';
CREATE VIEW v_supplier_receiving_quality AS SELECT s.supplier_code,SUM(l.received_qty) received_qty,SUM(l.rejected_qty) rejected_qty,ROUND(100*SUM(l.accepted_qty)/NULLIF(SUM(l.received_qty),0),2) acceptance_pct FROM inbound_shipment s JOIN goods_receipt r ON r.shipment_id=s.id JOIN goods_receipt_line l ON l.receipt_id=r.id GROUP BY s.supplier_code;
