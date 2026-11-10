-- Warehouse schema, revision 2.
CREATE TABLE customers (
    id           BIGINT PRIMARY KEY,
    email        TEXT NOT NULL,
    customer_id  INTEGER NOT NULL,
    created_at   TIMESTAMP NOT NULL,
    loyalty_tier TEXT
);

CREATE TABLE orders (
    id           BIGINT PRIMARY KEY,
    customer_id  INTEGER NOT NULL REFERENCES customers(id),
    total        NUMERIC(12, 2) NOT NULL,
    status       TEXT NOT NULL
);

ALTER TABLE orders ADD COLUMN currency CHAR(3) DEFAULT 'USD';
