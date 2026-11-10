-- Warehouse schema, revision 1.
CREATE TABLE customers (
    id           SERIAL PRIMARY KEY,
    email        VARCHAR(255) NOT NULL,
    cust_id      INTEGER NOT NULL,
    created_at   DATE NOT NULL
);

CREATE TABLE orders (
    id           BIGINT PRIMARY KEY,
    customer_id  INTEGER NOT NULL REFERENCES customers(id),
    total        NUMERIC(10, 2) NOT NULL,
    notes        TEXT
);
