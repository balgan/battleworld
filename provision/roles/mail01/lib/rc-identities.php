<?php
// Runs inside the webmail container as www-data (see mail_seed_identities in stack.sh), never by the web server.
// Pre-creates the Roundcube account and default identity of every mailbox, so each person has their display name,
// organisation and signature the first time they sign in.
//   stdin    identities.tsv: email <TAB> display name <TAB> organisation <TAB> signature ("\n" and "\\" escaped)
//   argv[1]  IMAP host exactly as Roundcube stores it in users.mail_host
$host = $argv[1] ?? 'mailserver';
$db = new PDO('sqlite:/var/roundcube/db/sqlite.db');
$db->setAttribute(PDO::ATTR_ERRMODE, PDO::ERRMODE_EXCEPTION);
$db->exec('PRAGMA busy_timeout = 15000');
$find = $db->prepare('SELECT user_id FROM users WHERE username = ? AND mail_host = ?');
$user = $db->prepare("INSERT INTO users (username, mail_host, created, language) VALUES (?, ?, ?, 'en_US')");
$ident = $db->prepare('INSERT INTO identities (user_id, changed, standard, name, organization, email, signature, html_signature)'
    . ' VALUES (?, ?, 1, ?, ?, ?, ?, 0)');
$now = gmdate('Y-m-d H:i:s');
$seen = 0;
$added = 0;
$db->beginTransaction();
while (($line = fgets(STDIN)) !== false) {
    $line = rtrim($line, "\r\n");
    if ($line === '') {
        continue;
    }
    $f = explode("\t", $line);
    if (count($f) != 4 || strpos($f[0], '@') === false) {
        fwrite(STDERR, "identities: malformed line " . ($seen + 1) . "\n");
        exit(1);
    }
    $seen++;
    list($email, $name, $org, $signature) = $f;
    $find->execute([$email, $host]);
    if ($find->fetchColumn() !== false) {
        continue;
    }
    $user->execute([$email, $host, $now]);
    $ident->execute([$db->lastInsertId(), $now, $name, $org, $email, strtr($signature, ['\\\\' => '\\', '\\n' => "\n"])]);
    $added++;
}
$db->commit();
echo "webmail identities: $seen listed, $added created\n";
