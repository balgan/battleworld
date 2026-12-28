<?php
/**
 * Customer document library.
 */

function documents_index()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];
    $total = (int)db_value('SELECT COUNT(*) FROM documents WHERE customer_id = $1', array($cid));
    $pg = paginate($total, param('page', 1), per_page());
    $rows = db_all(
        'SELECT d.*, u.full_name AS uploader FROM documents d LEFT JOIN users u ON u.id = d.uploaded_by
          WHERE d.customer_id = $1 ORDER BY d.uploaded_at DESC LIMIT ' . $pg['per_page'] . ' OFFSET ' . $pg['offset'],
        array($cid)
    );
    audit('list_documents');
    render('customer/documents', array(
        'title' => 'Documents',
        'nav' => 'documents',
        'user' => $user,
        'rows' => $rows,
        'pg' => $pg,
        'types' => site('profile.portal.document_types', array()),
        'maxMb' => (int)db_value("SELECT value FROM settings WHERE key = 'max_upload_mb'") ?: 25,
    ));
}

function documents_upload()
{
    $user = require_customer();
    $cid = (int)$user['customer_id'];
    if (!is_post()) {
        redirect('/documents');
    }

    $allowed = array(
        'application/pdf',
        'image/jpeg',
        'image/png',
        'image/gif',
        'image/tiff',
        'text/plain',
        'application/msword',
        'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
    );
    $maxMb = (int)db_value("SELECT value FROM settings WHERE key = 'max_upload_mb'") ?: 25;
    $docType = trim((string)param('doc_type'));
    $file = isset($_FILES['document']) ? $_FILES['document'] : null;

    if (!$file || $file['error'] === UPLOAD_ERR_NO_FILE) {
        flash('error', 'Choose a file to upload.');
    } elseif ($file['error'] !== UPLOAD_ERR_OK) {
        flash('error', 'The upload did not complete (code ' . (int)$file['error'] . '). Files can be up to ' . $maxMb . ' MB.');
    } elseif (!in_array($file['type'], $allowed, true)) {
        flash('error', 'That file type is not accepted. Please upload a PDF, an image or a Word document.');
    } elseif ($file['size'] > $maxMb * 1048576) {
        flash('error', 'Files can be up to ' . $maxMb . ' MB.');
    } else {
        if ($docType === '') {
            $docType = 'Other';
        }
        $dir = UPLOAD_DIR . '/' . $cid;
        if (!is_dir($dir)) {
            mkdir($dir, 0775, true);
        }
        $name = $file['name'];
        if (move_uploaded_file($file['tmp_name'], $dir . '/' . $name)) {
            $id = db()->insert('documents', array(
                'customer_id' => $cid,
                'doc_type' => $docType,
                'filename' => $name,
                'stored_name' => $cid . '/' . $name,
                'size_bytes' => (int)$file['size'],
                'uploaded_by' => (int)$user['id'],
            ));
            audit('upload_document', 'document_id=' . $id . ' name=' . $name . ' type=' . $file['type'] . ' size=' . (int)$file['size']);
            flash('success', 'Thanks. "' . $name . '" was uploaded and sent to our team.');
        } else {
            flash('error', 'The file could not be stored. Please try again.');
        }
    }
    redirect('/documents');
}

function documents_download()
{
    $user = require_login();
    $id = (int)param('id');
    $doc = db_row('SELECT * FROM documents WHERE id = $1', array($id));
    if (!$doc) {
        not_found('That document could not be found.');
    }
    $path = UPLOAD_DIR . '/' . $doc['stored_name'];
    if (!is_file($path)) {
        audit('download_document', 'document_id=' . $id . ' missing');
        fail_page(404, 'File unavailable', 'This document has been archived and is no longer available online. Please contact support for a copy.');
    }
    audit('download_document', 'document_id=' . $id . ' name=' . $doc['filename'] . ' customer_id=' . $doc['customer_id']);
    header('Content-Type: ' . content_type_for($doc['filename']));
    header('Content-Length: ' . filesize($path));
    header('Content-Disposition: attachment; filename="' . str_replace('"', '', basename($doc['filename'])) . '"');
    header('X-Content-Type-Options: nosniff');
    readfile($path);
}
