# RollingStone MCP Academy

Standalone educational companion to RollingStone MCP Agentic Procurement, designed for YouTube recording. Java 21, Spring Boot 3.5.16, Thymeleaf, Bootstrap 5.3.3. Uses the Bright Blue palette of TurfClub Academy (https://github.com/binitdatta/turfclub-academy), adapted to this curriculum. No live service credentials or connections needed. Loopback only.

## Run
From this directory: `mvn clean verify` then `mvn spring-boot:run`. Open http://127.0.0.1:8131/. Override port with ACADEMY_PORT if necessary.

## Content
51 lessons in 10 menus; 39 actual source snapshots from delivered packages and supplied SQL schemas. Snapshot origins appear on source panels; local changes may differ. Python foundation and Alex lessons explain known behavior but do not include complete underlying source snapshots. No README, realm export, seed data, .env or audit journal is copied into the application. The app does not read arbitrary files or execute business commands. Static curriculum HTML is trusted bundled material, not user input.

## UI
Responsive dropdowns, curriculum search, previous/next navigation, presenter mode, code copying, horizontal architecture layers. Bootstrap and icons are loaded from CDN; basic JS dropdown fallback works if Bootstrap JS is absent, but full Bootstrap styling requires connectivity. Presenter mode stored per browser tab session.

## Scope
The existing read-only POC has four REST services, four MCP servers, 39 validated tools. Alex remains supplier-only. Multi-domain routing, transactions, persistent governance and budget enforcement are design/roadmap topics, not implemented by this Academy.

## Verification
Maven tests cover the home page, every lesson route and unknown-route rejection. Run `mvn clean verify` on your Mac; the packaging environment lacks Maven and network access, so no build or rendered-browser claim is made.

mysql -u root -p <<'SQL'

CREATE USER IF NOT EXISTS
'rollingstone_ai_employee_app'@'localhost'
IDENTIFIED BY 'localroot';

GRANT SELECT ON ai_employee_db.*
TO 'rollingstone_ai_employee_app'@'localhost';

SHOW GRANTS FOR 'rollingstone_ai_employee_app'@'localhost';

SQL

export ROLLINGSTONE_HOME=/Users/binitdatta/Development/MCP/rollingstone-mcp-agentic-procurement