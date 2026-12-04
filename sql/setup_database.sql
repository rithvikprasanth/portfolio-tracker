-- One-time setup. Run as the MySQL root user (e.g. in MySQL Workbench).
-- BEFORE RUNNING: replace CHANGE_ME with your own strong password,
-- and put the same password in your .env file as DB_PASSWORD.

-- utf8mb4 stores every Unicode character (AMFI scheme names contain curly quotes like ’).
CREATE DATABASE IF NOT EXISTS portfolio_tracker
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;

-- A second, throwaway copy that pytest wipes and rebuilds, so tests never touch your real data.
CREATE DATABASE IF NOT EXISTS portfolio_tracker_test
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_0900_ai_ci;

-- A separate app user, so the app never logs in as root.
CREATE USER IF NOT EXISTS 'portfolio_app'@'localhost' IDENTIFIED BY 'CHANGE_ME';

-- Full rights on these two databases only: the app can create tables/views there,
-- but cannot touch any other database or create users.
GRANT ALL PRIVILEGES ON portfolio_tracker.*      TO 'portfolio_app'@'localhost';
GRANT ALL PRIVILEGES ON portfolio_tracker_test.* TO 'portfolio_app'@'localhost';
