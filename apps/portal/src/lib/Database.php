<?php
/**
 * Thin PostgreSQL access layer.
 */
class Database
{
    private $conn = null;
    private $columnCache = array();

    /** Statements executed during this request (shown in the trace panel). */
    public $queries = array();

    /** Last error message reported by the server. */
    public $error = '';

    /** Set when the server could not be reached, so shutdown logging does not retry. */
    public $unavailable = false;

    public function connect()
    {
        if ($this->conn) {
            return $this->conn;
        }
        $dsn = sprintf(
            "host=%s port=%s dbname=%s user=%s password='%s' connect_timeout=5",
            DB_HOST,
            DB_PORT,
            DB_NAME,
            DB_USER,
            addcslashes(DB_PASS, "'\\")
        );
        $this->conn = @pg_connect($dsn);
        if (!$this->conn) {
            $this->unavailable = true;
            $detail = APP_DEBUG ? 'Unable to connect to PostgreSQL at ' . DB_HOST . ':' . DB_PORT . ' as ' . DB_USER . '.' : '';
            fail_page(503, 'Service temporarily unavailable', 'The portal cannot reach its database right now. Please try again in a few minutes.', $detail);
        }
        @pg_query($this->conn, "SET TIME ZONE 'UTC'");
        return $this->conn;
    }

    /** Run a statement as-is. Returns a result resource or false. */
    public function query($sql)
    {
        $conn = $this->connect();
        $start = microtime(true);
        $result = @pg_query($conn, $sql);
        $this->remember($sql, $start, $result);
        return $result;
    }

    /** Run a statement with bound parameters. Returns a result resource or false. */
    public function execute($sql, $params = array())
    {
        $conn = $this->connect();
        $start = microtime(true);
        $result = @pg_query_params($conn, $sql, $params);
        $this->remember($sql, $start, $result, $params);
        return $result;
    }

    private function remember($sql, $start, $result, $params = null)
    {
        $entry = array('sql' => $sql, 'ms' => round((microtime(true) - $start) * 1000, 2), 'ok' => $result !== false);
        if ($params) {
            $entry['params'] = $params;
        }
        if ($result === false) {
            $this->error = (string)pg_last_error($this->conn);
            $entry['error'] = $this->error;
        }
        $this->queries[] = $entry;
    }

    public function fetchAll($result)
    {
        if (!$result) {
            return array();
        }
        $rows = pg_fetch_all($result);
        return $rows ? $rows : array();
    }

    /** Table column names, used by insert() and update() to build statements from form data. */
    public function columns($table)
    {
        if (!isset($this->columnCache[$table])) {
            $res = $this->execute(
                'SELECT column_name FROM information_schema.columns WHERE table_schema = current_schema() AND table_name = $1 ORDER BY ordinal_position',
                array($table)
            );
            $cols = array();
            foreach ($this->fetchAll($res) as $row) {
                $cols[] = $row['column_name'];
            }
            $this->columnCache[$table] = $cols;
        }
        return $this->columnCache[$table];
    }

    private function prepareValue($value)
    {
        if (is_array($value)) {
            return json_encode($value);
        }
        if (is_bool($value)) {
            return $value ? 't' : 'f';
        }
        if ($value === '') {
            return null;
        }
        return $value;
    }

    /** INSERT a row from an associative array; keys that are not columns are ignored. */
    public function insert($table, $data, $returning = 'id')
    {
        $cols = array();
        $marks = array();
        $values = array();
        foreach ($this->columns($table) as $col) {
            if (array_key_exists($col, $data)) {
                $cols[] = '"' . $col . '"';
                $values[] = $this->prepareValue($data[$col]);
                $marks[] = '$' . count($values);
            }
        }
        if (!$cols) {
            return false;
        }
        $sql = 'INSERT INTO ' . $table . ' (' . implode(', ', $cols) . ') VALUES (' . implode(', ', $marks) . ')';
        if ($returning) {
            $sql .= ' RETURNING ' . $returning;
        }
        $res = $this->execute($sql, $values);
        if ($res === false) {
            return false;
        }
        if ($returning) {
            $row = pg_fetch_row($res);
            return $row ? $row[0] : true;
        }
        return true;
    }

    /** UPDATE one row by key from an associative array; keys that are not columns are ignored. */
    public function update($table, $data, $keyColumn, $keyValue)
    {
        $sets = array();
        $values = array();
        foreach ($this->columns($table) as $col) {
            if ($col === $keyColumn) {
                continue;
            }
            if (array_key_exists($col, $data)) {
                $values[] = $this->prepareValue($data[$col]);
                $sets[] = '"' . $col . '" = $' . count($values);
            }
        }
        if (!$sets) {
            return true;
        }
        $values[] = $keyValue;
        $sql = 'UPDATE ' . $table . ' SET ' . implode(', ', $sets) . ' WHERE "' . $keyColumn . '" = $' . count($values);
        return $this->execute($sql, $values) !== false;
    }
}

function db()
{
    static $db = null;
    if ($db === null) {
        $db = new Database();
    }
    return $db;
}

/** Parameterised query returning all rows. */
function db_all($sql, $params = array())
{
    $res = db()->execute($sql, $params);
    if ($res === false) {
        db_fail($sql);
    }
    return db()->fetchAll($res);
}

function db_row($sql, $params = array())
{
    $rows = db_all($sql, $params);
    return $rows ? $rows[0] : null;
}

function db_value($sql, $params = array())
{
    $res = db()->execute($sql, $params);
    if ($res === false) {
        db_fail($sql);
    }
    $row = pg_fetch_row($res);
    return $row ? $row[0] : null;
}

function db_exec($sql, $params = array())
{
    $res = db()->execute($sql, $params);
    if ($res === false) {
        db_fail($sql);
    }
    return pg_affected_rows($res);
}

/** Query assembled by the caller (list filters and sorting). */
function db_select($sql)
{
    $res = db()->query($sql);
    if ($res === false) {
        db_fail($sql);
    }
    return db()->fetchAll($res);
}

function db_fail($sql)
{
    error_log('SQL error: ' . db()->error . ' | ' . $sql);
    if (APP_DEBUG) {
        fail_page(500, 'Database error', 'The request could not be completed.', db()->error . "\n\n" . $sql);
    }
    fail_page(500, 'Something went wrong', 'We could not complete your request. Please try again, or contact support if the problem continues.');
}
