<?php
/**
 * File-backed cache for rendered page fragments (dashboard widgets, charts).
 *
 * Content is buffered in memory and written once when the object goes out of
 * scope, so a page that renders several widgets only touches the disk at the
 * end of the request.
 */
class FragmentCache
{
    public $path = '';
    public $content = '';
    public $ttl = 120;
    public $dirty = false;

    public function __construct($key = '', $ttl = 120)
    {
        if ($key !== '') {
            $this->path = APP_ROOT . '/storage/cache/' . preg_replace('/[^A-Za-z0-9_\-]/', '_', $key) . '.html';
        }
        $this->ttl = (int)$ttl;
    }

    public function fresh()
    {
        return $this->path !== '' && is_file($this->path) && (time() - filemtime($this->path)) < $this->ttl;
    }

    public function read()
    {
        return (string)@file_get_contents($this->path);
    }

    public function put($content)
    {
        $this->content = $content;
        $this->dirty = true;
        return $content;
    }

    public function flush()
    {
        if ($this->dirty && $this->path !== '') {
            @file_put_contents($this->path, $this->content, LOCK_EX);
            $this->dirty = false;
        }
    }

    public function __destruct()
    {
        $this->flush();
    }
}
