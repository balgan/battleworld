<?php
/**
 * Secure messaging between customers and staff.
 */

function message_threads($customerId = null, $onlyUnread = false, $limit = 200, $offset = 0)
{
    $params = array();
    $filter = '';
    if ($customerId !== null) {
        $params[] = (int)$customerId;
        $filter = 'WHERE customer_id = $1';
    }
    $sql = 'SELECT t.thread_id, t.customer_id, t.cnt, t.unread_staff, t.unread_customer,
                   f.subject, l.body AS last_body, l.sender_name AS last_sender, l.from_staff AS last_from_staff, l.created_at AS last_at,
                   c.display_name, c.customer_no
              FROM (SELECT thread_id, MIN(customer_id) AS customer_id, COUNT(*) AS cnt, MIN(id) AS first_id, MAX(id) AS last_id,
                           SUM(CASE WHEN from_staff AND NOT is_read THEN 1 ELSE 0 END) AS unread_customer,
                           SUM(CASE WHEN NOT from_staff AND NOT is_read THEN 1 ELSE 0 END) AS unread_staff
                      FROM messages ' . $filter . ' GROUP BY thread_id) t
              JOIN messages f ON f.id = t.first_id
              JOIN messages l ON l.id = t.last_id
              JOIN customers c ON c.id = t.customer_id '
        . ($onlyUnread ? 'WHERE t.unread_staff > 0 ' : '')
        . 'ORDER BY l.created_at DESC LIMIT ' . (int)$limit . ' OFFSET ' . (int)$offset;
    return db_all($sql, $params);
}

function messages_index()
{
    $user = require_customer();
    $threads = message_threads((int)$user['customer_id']);
    audit('list_messages');
    render('customer/messages', array(
        'title' => 'Messages',
        'nav' => 'messages',
        'user' => $user,
        'threads' => $threads,
    ));
}

function messages_thread()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];
    $threadId = (int)param('id');
    $messages = db_all('SELECT * FROM messages WHERE thread_id = $1 AND customer_id = $2 ORDER BY created_at, id', array($threadId, $cid));
    if (!$messages) {
        not_found('That conversation could not be found.');
    }
    db_exec('UPDATE messages SET is_read = TRUE WHERE thread_id = $1 AND customer_id = $2 AND from_staff', array($threadId, $cid));
    audit('view_thread', 'thread_id=' . $threadId);
    render('customer/thread', array(
        'title' => 'Conversation',
        'nav' => 'messages',
        'user' => $user,
        'messages' => $messages,
        'threadId' => $threadId,
    ));
}

function messages_compose()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];
    $customer = customer_by_id($cid);
    $error = '';
    $subject = (string)param('subject');
    $body = (string)param('body');

    if (is_post()) {
        if (trim($subject) === '' || trim($body) === '') {
            $error = 'Please enter a subject and a message.';
        } else {
            $threadId = (int)db_value('SELECT COALESCE(MAX(thread_id), 0) + 1 FROM messages');
            db()->insert('messages', array(
                'thread_id' => $threadId,
                'customer_id' => $cid,
                'sender_name' => $customer['display_name'],
                'from_staff' => false,
                'subject' => $subject,
                'body' => $body,
                'is_read' => false,
            ));
            audit('send_message', 'thread_id=' . $threadId . ' subject=' . substr($subject, 0, 120));
            flash('success', 'Your message was sent. We usually reply within one business day.');
            redirect(url('/messages/thread', array('id' => $threadId)));
        }
    }

    render('customer/compose', array(
        'title' => 'New message',
        'nav' => 'messages',
        'user' => $user,
        'error' => $error,
        'subject' => $subject,
        'body' => $body,
        'subjects' => site('profile.portal.message_subjects', array()),
    ));
}

function messages_reply()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];
    $threadId = (int)param('thread_id');
    $body = (string)param('body');
    $first = db_row('SELECT * FROM messages WHERE thread_id = $1 AND customer_id = $2 ORDER BY id LIMIT 1', array($threadId, $cid));
    if (!is_post() || !$first) {
        redirect('/messages');
    }
    if (trim($body) === '') {
        flash('error', 'Please type a reply before sending.');
    } else {
        $customer = customer_by_id($cid);
        $subject = stripos($first['subject'], 're:') === 0 ? $first['subject'] : 'Re: ' . $first['subject'];
        db()->insert('messages', array(
            'thread_id' => $threadId,
            'customer_id' => $cid,
            'sender_name' => $customer['display_name'],
            'from_staff' => false,
            'subject' => $subject,
            'body' => $body,
            'is_read' => false,
        ));
        audit('send_message', 'thread_id=' . $threadId . ' reply');
        flash('success', 'Reply sent.');
    }
    redirect(url('/messages/thread', array('id' => $threadId)));
}
