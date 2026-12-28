<?php
$meta['layout'] = false;
header('Content-Type: image/svg+xml');
header('Cache-Control: public, max-age=86400');
echo logo_svg_file();
