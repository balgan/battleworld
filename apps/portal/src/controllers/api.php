<?php
/**
 * REST API v1 (JSON, bearer tokens) and its documentation pages.
 */

function api_send($data, $status = 200)
{
    http_response_code($status);
    header('Content-Type: application/json; charset=utf-8');
    header('Access-Control-Allow-Origin: *');
    header('Access-Control-Allow-Headers: Authorization, Content-Type, X-API-Key');
    header('Cache-Control: no-store');
    echo json_encode($data, JSON_UNESCAPED_SLASHES | JSON_PARTIAL_OUTPUT_ON_ERROR);
    exit;
}

function api_error($status, $code, $message)
{
    api_send(array('error' => $code, 'message' => $message), $status);
}

function api_input()
{
    $raw = file_get_contents('php://input');
    $data = json_decode((string)$raw, true);
    if (is_array($data)) {
        return $data;
    }
    return $_POST;
}

function api_bearer_token()
{
    $header = '';
    if (!empty($_SERVER['HTTP_AUTHORIZATION'])) {
        $header = $_SERVER['HTTP_AUTHORIZATION'];
    } elseif (!empty($_SERVER['REDIRECT_HTTP_AUTHORIZATION'])) {
        $header = $_SERVER['REDIRECT_HTTP_AUTHORIZATION'];
    } elseif (function_exists('apache_request_headers')) {
        foreach (apache_request_headers() as $name => $value) {
            if (strtolower($name) === 'authorization') {
                $header = $value;
            }
        }
    }
    if (stripos($header, 'Bearer ') === 0) {
        return trim(substr($header, 7));
    }
    return '';
}

/** Resolve the caller from a bearer token or an X-API-Key header. Returns the claims. */
function api_authenticate()
{
    $token = api_bearer_token();
    if ($token !== '') {
        $claims = Jwt::decode($token, JWT_SECRET);
        if ($claims === false) {
            api_error(401, 'invalid_token', 'The access token is invalid or has expired.');
        }
        $GLOBALS['api_claims'] = $claims;
        return $claims;
    }
    if (!empty($_SERVER['HTTP_X_API_KEY'])) {
        $user = db_row('SELECT * FROM users WHERE api_key = $1 AND is_active', array($_SERVER['HTTP_X_API_KEY']));
        if ($user) {
            $claims = api_claims_for($user);
            $GLOBALS['api_claims'] = $claims;
            return $claims;
        }
        api_error(401, 'invalid_api_key', 'The API key is not recognised.');
    }
    api_error(401, 'unauthorized', 'Send a bearer token in the Authorization header. Obtain one from POST /api/v1/auth/login.');
}

function api_claims_for($user)
{
    $now = time();
    return array(
        'iss' => 'portal',
        'sub' => (int)$user['id'],
        'username' => $user['username'],
        'role' => $user['role'],
        'customer_id' => $user['customer_id'] !== null ? (int)$user['customer_id'] : null,
        'iat' => $now,
        'exp' => $now + 28800,
    );
}

function api_require_admin($claims)
{
    if (!isset($claims['role']) || $claims['role'] !== 'admin') {
        audit('api_access_denied', request_path());
        api_error(403, 'forbidden', 'This endpoint requires the admin role.');
    }
}

function api_customer_payload($customer)
{
    $customer['extra'] = json_field($customer['extra']);
    $customer['id'] = (int)$customer['id'];
    $customer['payment_methods'] = db_all(
        'SELECT id, brand, card_number, last4, exp, billing_zip FROM payment_methods WHERE customer_id = $1 ORDER BY id',
        array($customer['id'])
    );
    return $customer;
}

function api_dispatch($path)
{
    $method = isset($_SERVER['REQUEST_METHOD']) ? $_SERVER['REQUEST_METHOD'] : 'GET';
    if ($method === 'OPTIONS') {
        header('Access-Control-Allow-Methods: GET, POST, OPTIONS');
        api_send(array('ok' => true));
    }
    if ($path === '' || $path === '/') {
        api_send(array('name' => site('profile.portal.name') . ' API', 'version' => 'v1', 'docs' => '/api/docs'));
    }

    if ($path === '/health') {
        api_send(array('status' => 'ok', 'version' => APP_VERSION, 'time' => gmdate('c')));
    }

    if ($path === '/auth/login') {
        if ($method !== 'POST') {
            api_error(405, 'method_not_allowed', 'Use POST.');
        }
        $input = api_input();
        $username = isset($input['username']) ? (string)$input['username'] : '';
        $password = isset($input['password']) ? (string)$input['password'] : '';
        $user = db_row('SELECT * FROM users WHERE username = $1', array($username));
        if (!$user || $user['password_md5'] !== md5($password) || !pg_bool($user['is_active'])) {
            audit('api_login_failed', $user ? 'bad password' : 'unknown username', $username);
            api_error(401, 'invalid_credentials', 'The username or password is incorrect.');
        }
        $claims = api_claims_for($user);
        $GLOBALS['api_claims'] = $claims;
        audit('api_login', 'role=' . $user['role'], $user['username']);
        api_send(array(
            'token' => Jwt::encode($claims, JWT_SECRET, 'HS256'),
            'token_type' => 'Bearer',
            'expires_in' => 28800,
            'user' => array(
                'id' => (int)$user['id'],
                'username' => $user['username'],
                'role' => $user['role'],
                'customer_id' => $claims['customer_id'],
                'full_name' => $user['full_name'],
            ),
        ));
    }

    $claims = api_authenticate();

    if ($path === '/me') {
        $customer = !empty($claims['customer_id']) ? customer_by_id($claims['customer_id']) : null;
        audit('api_me');
        api_send(array(
            'user' => array(
                'id' => isset($claims['sub']) ? $claims['sub'] : null,
                'username' => isset($claims['username']) ? $claims['username'] : null,
                'role' => isset($claims['role']) ? $claims['role'] : null,
                'customer_id' => isset($claims['customer_id']) ? $claims['customer_id'] : null,
            ),
            'customer' => $customer ? api_customer_payload($customer) : null,
        ));
    }

    if (preg_match('#^/customers/(\d+)$#', $path, $m)) {
        $customer = db_row('SELECT * FROM customers WHERE id = $1', array((int)$m[1]));
        if (!$customer) {
            api_error(404, 'not_found', 'No ' . vocab('customer') . ' with that id.');
        }
        audit('api_get_customer', 'customer_id=' . $m[1]);
        api_send(array('customer' => api_customer_payload($customer)));
    }

    if (preg_match('#^/customers/(\d+)/records$#', $path, $m)) {
        $rows = db_all('SELECT * FROM records WHERE customer_id = $1 ORDER BY created_at DESC', array((int)$m[1]));
        foreach ($rows as $i => $row) {
            $rows[$i]['data'] = json_field($row['data']);
        }
        audit('api_list_records', 'customer_id=' . $m[1]);
        api_send(array('customer_id' => (int)$m[1], 'count' => count($rows), 'records' => $rows));
    }

    if (preg_match('#^/customers/(\d+)/invoices$#', $path, $m)) {
        $rows = db_all('SELECT * FROM invoices WHERE customer_id = $1 ORDER BY issued DESC', array((int)$m[1]));
        audit('api_list_invoices', 'customer_id=' . $m[1]);
        api_send(array('customer_id' => (int)$m[1], 'count' => count($rows), 'invoices' => $rows));
    }

    if (preg_match('#^/invoices/(\d+)$#', $path, $m)) {
        $invoice = db_row('SELECT * FROM invoices WHERE id = $1', array((int)$m[1]));
        if (!$invoice) {
            api_error(404, 'not_found', 'No ' . vocab('invoice') . ' with that id.');
        }
        $invoice['items'] = db_all('SELECT id, description, amount FROM invoice_items WHERE invoice_id = $1 ORDER BY id', array((int)$m[1]));
        $invoice['customer'] = db_row('SELECT id, customer_no, display_name, email, phone, street, city, state, zip FROM customers WHERE id = $1',
            array((int)$invoice['customer_id']));
        audit('api_get_invoice', 'invoice_id=' . $m[1]);
        api_send(array('invoice' => $invoice));
    }

    if ($path === '/users') {
        api_require_admin($claims);
        $rows = db_all('SELECT id, username, email, password_md5, role, customer_id, full_name, api_key, last_login, is_active, created_at FROM users ORDER BY id');
        audit('api_list_users', 'rows=' . count($rows));
        api_send(array('count' => count($rows), 'users' => $rows));
    }

    if ($path === '/settings') {
        api_require_admin($claims);
        $settings = array();
        foreach (db_all('SELECT key, value FROM settings ORDER BY key') as $row) {
            $settings[$row['key']] = $row['value'];
        }
        audit('api_get_settings');
        api_send(array('settings' => $settings));
    }

    api_error(404, 'not_found', 'Unknown endpoint. See /api/docs.');
}

/* ---- Documentation ------------------------------------------------------ */

function api_spec()
{
    $customer = vocab('customer');
    $bearer = array(array('bearerAuth' => array()));
    $idParam = array(array('name' => 'id', 'in' => 'path', 'required' => true, 'schema' => array('type' => 'integer'), 'example' => 1001));
    $json = function ($description, $example) {
        return array('description' => $description, 'content' => array('application/json' => array('example' => $example)));
    };
    $unauth = $json('Missing or invalid token', array('error' => 'invalid_token', 'message' => 'The access token is invalid or has expired.'));

    return array(
        'openapi' => '3.0.3',
        'info' => array(
            'title' => site('profile.portal.name') . ' API',
            'version' => '1.0.0',
            'description' => 'Programmatic access to ' . site('company.name') . ' ' . $customer . ' data for the mobile app and partner integrations.',
            'contact' => array('email' => site('company.emails.support')),
        ),
        'servers' => array(array('url' => portal_base_url() . '/api/v1')),
        'components' => array(
            'securitySchemes' => array(
                'bearerAuth' => array('type' => 'http', 'scheme' => 'bearer', 'bearerFormat' => 'JWT'),
                'apiKey' => array('type' => 'apiKey', 'in' => 'header', 'name' => 'X-API-Key'),
            ),
        ),
        'paths' => array(
            '/auth/login' => array('post' => array(
                'summary' => 'Exchange a username and password for an access token',
                'tags' => array('Authentication'),
                'requestBody' => array('required' => true, 'content' => array('application/json' => array(
                    'example' => array('username' => 'jsmith', 'password' => 'secret'),
                ))),
                'responses' => array(
                    '200' => $json('Token issued (HS256, valid for 8 hours)', array('token' => 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9...', 'token_type' => 'Bearer',
                        'expires_in' => 28800, 'user' => array('id' => 42, 'username' => 'jsmith', 'role' => 'customer', 'customer_id' => 1001))),
                    '401' => $json('Bad credentials', array('error' => 'invalid_credentials', 'message' => 'The username or password is incorrect.')),
                ),
            )),
            '/me' => array('get' => array(
                'summary' => 'Current user and linked ' . $customer . ' record',
                'tags' => array('Account'),
                'security' => $bearer,
                'responses' => array('200' => $json('Caller identity', array('user' => array('id' => 42, 'username' => 'jsmith', 'role' => 'customer', 'customer_id' => 1001),
                    'customer' => array('id' => 1001, 'customer_no' => '...', 'display_name' => '...'))), '401' => $unauth),
            )),
            '/customers/{id}' => array('get' => array(
                'summary' => 'Retrieve ' . a_or_an($customer) . ' ' . $customer . ' record',
                'tags' => array(vocab_uc('customer', true)),
                'security' => $bearer,
                'parameters' => $idParam,
                'responses' => array('200' => $json(vocab_uc('customer') . ' with profile fields and payment methods', array('customer' => array('id' => 1001, 'customer_no' => '...',
                    'display_name' => '...', 'email' => '...', 'tax_id' => '...', 'extra' => new stdClass(), 'payment_methods' => array()))), '401' => $unauth,
                    '404' => $json('Not found', array('error' => 'not_found'))),
            )),
            '/customers/{id}/records' => array('get' => array(
                'summary' => 'List ' . vocab('record', true) . (has_secondary() ? ' and ' . vocab('secondary_record', true) : '') . ' for ' . a_or_an($customer) . ' ' . $customer,
                'tags' => array(vocab_uc('customer', true)),
                'security' => $bearer,
                'parameters' => $idParam,
                'responses' => array('200' => $json('Records', array('customer_id' => 1001, 'count' => 1, 'records' => array(array('id' => 1, 'kind' => 'primary',
                    'ref' => '...', 'status' => '...', 'data' => new stdClass())))), '401' => $unauth),
            )),
            '/customers/{id}/invoices' => array('get' => array(
                'summary' => 'List ' . vocab('invoice', true) . ' for ' . a_or_an($customer) . ' ' . $customer,
                'tags' => array(vocab_uc('customer', true)),
                'security' => $bearer,
                'parameters' => $idParam,
                'responses' => array('200' => $json(vocab_uc('invoice', true), array('customer_id' => 1001, 'count' => 1, 'invoices' => array(array('id' => 1,
                    'invoice_no' => 'INV-2026-20001', 'status' => 'Open', 'total' => '120.00')))), '401' => $unauth),
            )),
            '/invoices/{id}' => array('get' => array(
                'summary' => 'Retrieve ' . a_or_an(vocab('invoice')) . ' ' . vocab('invoice') . ' with line items',
                'tags' => array(vocab_uc('invoice', true)),
                'security' => $bearer,
                'parameters' => array(array('name' => 'id', 'in' => 'path', 'required' => true, 'schema' => array('type' => 'integer'), 'example' => 1)),
                'responses' => array('200' => $json(vocab_uc('invoice'), array('invoice' => array('id' => 1, 'invoice_no' => 'INV-2026-20001', 'total' => '120.00',
                    'items' => array(array('id' => 1, 'description' => '...', 'amount' => '120.00'))))), '401' => $unauth),
            )),
            '/users' => array('get' => array(
                'summary' => 'List portal users (admin role)',
                'tags' => array('Administration'),
                'security' => $bearer,
                'responses' => array('200' => $json('Users', array('count' => 1, 'users' => array(array('id' => 1, 'username' => 'admin', 'role' => 'admin')))),
                    '403' => $json('Admin role required', array('error' => 'forbidden'))),
            )),
            '/settings' => array('get' => array(
                'summary' => 'Read portal settings (admin role)',
                'tags' => array('Administration'),
                'security' => $bearer,
                'responses' => array('200' => $json('Settings', array('settings' => array('site_name' => site('profile.portal.name')))),
                    '403' => $json('Admin role required', array('error' => 'forbidden'))),
            )),
        ),
    );
}

function api_openapi()
{
    header('Content-Type: application/json; charset=utf-8');
    header('Access-Control-Allow-Origin: *');
    echo json_encode(api_spec(), JSON_UNESCAPED_SLASHES | JSON_PRETTY_PRINT);
}

function api_docs()
{
    render('api/docs', array('title' => 'API reference', 'spec' => api_spec()), 'bare');
}
