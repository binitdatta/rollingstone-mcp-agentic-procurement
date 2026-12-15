-- Additive; existing approval_request and approval_history remain authoritative.
CREATE TABLE IF NOT EXISTS procurement_approval_escalation (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 approval_request_id BIGINT UNSIGNED NOT NULL,
 previous_role VARCHAR(100) NOT NULL, next_role VARCHAR(100) NOT NULL,
 actor_subject VARCHAR(150) NOT NULL, comment_text VARCHAR(1000) NOT NULL,
 correlation_id VARCHAR(80) NOT NULL, created_at DATETIME(6) NOT NULL,
 FOREIGN KEY(approval_request_id) REFERENCES approval_request(id),
 UNIQUE(approval_request_id,previous_role)
) ENGINE=InnoDB;
CREATE TABLE IF NOT EXISTS procurement_approval_outbox (
 id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
 event_id CHAR(36) NOT NULL UNIQUE, approval_request_id BIGINT UNSIGNED NOT NULL,
 event_type VARCHAR(40) NOT NULL, payload JSON NOT NULL,
 correlation_id VARCHAR(80) NOT NULL, created_at DATETIME(6) NOT NULL,
 published_at DATETIME(6), INDEX(published_at,id),
 FOREIGN KEY(approval_request_id) REFERENCES approval_request(id)
) ENGINE=InnoDB;
