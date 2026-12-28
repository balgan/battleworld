<?php
/**
 * Route table and dispatcher.
 *
 * path => array(controller file, handler function)
 */
function route_table()
{
    return array(
        '/' => array('auth', 'auth_home'),
        '/login' => array('auth', 'auth_login'),
        '/logout' => array('auth', 'auth_logout'),
        '/register' => array('auth', 'auth_register'),
        '/forgot' => array('auth', 'auth_forgot'),
        '/reset' => array('auth', 'auth_reset'),
        '/healthz' => array('auth', 'auth_health'),

        '/dashboard' => array('dashboard', 'dashboard_index'),
        '/search' => array('dashboard', 'search_index'),
        '/preferences' => array('profile', 'preferences_save'),
        '/profile' => array('profile', 'profile_index'),
        '/profile/password' => array('profile', 'profile_password'),
        '/billing/payment-method' => array('invoices', 'payment_method'),

        '/records' => array('records', 'records_index'),
        '/records/view' => array('records', 'records_view'),

        '/invoices' => array('invoices', 'invoices_index'),
        '/invoices/view' => array('invoices', 'invoices_view'),
        '/invoices/print' => array('invoices', 'invoices_print'),
        '/invoices/pay' => array('invoices', 'invoices_pay'),

        '/documents' => array('documents', 'documents_index'),
        '/documents/upload' => array('documents', 'documents_upload'),
        '/documents/download' => array('documents', 'documents_download'),

        '/messages' => array('messages', 'messages_index'),
        '/messages/thread' => array('messages', 'messages_thread'),
        '/messages/compose' => array('messages', 'messages_compose'),
        '/messages/reply' => array('messages', 'messages_reply'),

        '/admin' => array('admin', 'admin_dashboard'),
        '/admin/customers' => array('admin', 'admin_customers'),
        '/admin/customers/view' => array('admin', 'admin_customer_view'),
        '/admin/customers/notes' => array('admin', 'admin_customer_notes'),
        '/admin/customers/export' => array('admin', 'admin_customers_export'),
        '/admin/records' => array('admin', 'admin_records'),
        '/admin/records/status' => array('admin', 'admin_record_status'),
        '/admin/invoices' => array('admin', 'admin_invoices'),
        '/admin/invoices/view' => array('admin', 'admin_invoice_view'),
        '/admin/messages' => array('admin', 'admin_messages'),
        '/admin/messages/thread' => array('admin', 'admin_message_thread'),
        '/admin/messages/reply' => array('admin', 'admin_message_reply'),
        '/admin/documents' => array('admin', 'admin_documents'),
        '/admin/audit' => array('admin', 'admin_audit'),

        '/admin/users' => array('admin_system', 'admin_users'),
        '/admin/users/save' => array('admin_system', 'admin_user_save'),
        '/admin/settings' => array('admin_system', 'admin_settings'),
        '/admin/tools' => array('admin_system', 'admin_tools'),
        '/admin/tools/ping' => array('admin_system', 'admin_tools_ping'),
        '/admin/tools/webhook' => array('admin_system', 'admin_tools_webhook'),
        '/admin/tools/backup' => array('admin_system', 'admin_tools_backup'),
        '/admin/tools/backup/download' => array('admin_system', 'admin_tools_backup_download'),

        '/api/docs' => array('api', 'api_docs'),
        '/api/docs/openapi.json' => array('api', 'api_openapi'),
    );
}

function dispatch()
{
    $path = request_path();

    if (strpos($path, '/api/v1') === 0) {
        $GLOBALS['route_name'] = 'api';
        require APP_ROOT . '/src/controllers/api.php';
        api_dispatch(substr($path, strlen('/api/v1')));
        return;
    }

    $routes = route_table();
    if (!isset($routes[$path])) {
        $GLOBALS['route_name'] = 'not_found';
        not_found();
    }
    list($file, $handler) = $routes[$path];
    $GLOBALS['route_name'] = $handler;
    require APP_ROOT . '/src/controllers/' . $file . '.php';
    $handler();
}
