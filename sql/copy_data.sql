COPY raw.{table_name}
FROM STDIN
WITH (
    FORMAT CSV,
    HEADER TRUE,
    DELIMITER '|',
    NULL '',
    ENCODING 'UTF8'
);
