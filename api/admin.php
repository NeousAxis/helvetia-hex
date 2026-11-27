<?php
// Helvetia Hex: masquer ou rétablir une action abusive. Protégé par la clé d'administration de config.php.
declare(strict_types=1);
require __DIR__ . '/lib.php';

header('X-Robots-Tag: noindex');
$form = '<form method="post"><p><input type="password" name="key" autocomplete="current-password" placeholder="Clé d\'administration" required></p><button type="submit">Afficher les actions</button></form>';
if (($_SERVER['REQUEST_METHOD'] ?? 'GET') !== 'POST') {
    page('Modération', $form);
}
$key = (string) ($_POST['key'] ?? '');
if ($key === '' || !hash_equals((string) cfg()['admin_key'], $key)) {
    sleep(2);
    page('Modération', '<p>Clé incorrecte.</p>' . $form, 403);
}
$id = (string) ($_POST['id'] ?? '');
$op = (string) ($_POST['op'] ?? '');
$note = '';
if (preg_match('/^[a-f0-9]{16}$/', $id) && in_array($op, ['hide', 'show'], true)) {
    $done = with_store(function (array &$store) use ($id, $op) {
        $i = find_action($store, $id);
        if ($i === null) {
            return false;
        }
        $st = $store['actions'][$i]['status'] ?? '';
        if ($op === 'hide' && $st === 'published') {
            $store['actions'][$i]['status'] = 'hidden';
        } elseif ($op === 'show' && $st === 'hidden') {
            $store['actions'][$i]['status'] = 'published';
        } else {
            return false;
        }
        return true;
    });
    $note = $done ? '<p>Modification enregistrée.</p>' : '<p>Aucune modification.</p>';
}
$names = communes();
$rows = '';
foreach (array_reverse(read_store()['actions']) as $a) {
    $st = $a['status'] ?? '';
    if ($st === 'removed') {
        continue;
    }
    $btn = '';
    if ($st === 'published' || $st === 'hidden') {
        $btn = '<form method="post"><input type="hidden" name="key" value="' . esc($key) . '"><input type="hidden" name="id" value="' . esc($a['id']) . '"><input type="hidden" name="op" value="' . ($st === 'published' ? 'hide' : 'show') . '"><button type="submit">' . ($st === 'published' ? 'Masquer' : 'Rétablir') . '</button></form>';
    }
    $rows .= '<tr><td>' . esc(['published' => 'Publiée', 'pending' => 'En attente', 'hidden' => 'Masquée'][$st] ?? $st) . '</td><td>' . esc($names[(string) $a['bfs']] ?? '') . '<br>' . esc($a['date']) . '</td><td><strong>' . esc($a['title']) . '</strong><br>' . esc($a['org']) . '<br><a href="' . esc($a['src']) . '" rel="noopener noreferrer nofollow" target="_blank">source</a></td><td>' . $btn . '</td></tr>';
}
page('Modération', $note . ($rows ? '<table><tr><th>État</th><th>Commune</th><th>Action</th><th></th></tr>' . $rows . '</table>' : '<p>Aucune action déclarée.</p>'));
