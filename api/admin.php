<?php
// Helvetia Hex: valider les déclarations en attente, reconnaître le domaine d'une administration, masquer ou rétablir.
// Protégé par la clé d'administration de config.php.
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
if (preg_match('/^[a-f0-9]{16}$/', $id) && in_array($op, ['hide', 'show', 'publish', 'trust'], true)) {
    $done = with_store(function (array &$store) use ($id, $op) {
        $i = find_action($store, $id);
        if ($i === null) {
            return false;
        }
        $a = &$store['actions'][$i];
        $st = $a['status'] ?? '';
        if ($op === 'hide' && ($st === 'published' || $st === 'review')) {
            $a['status'] = 'hidden';
        } elseif ($op === 'show' && $st === 'hidden') {
            $a['status'] = 'published';
        } elseif (($op === 'publish' || $op === 'trust') && $st === 'review') {
            $a['status'] = 'published';
            $a['published_at'] = gmdate('c');
            if ($op === 'trust' && !empty($a['domain'])) {
                // le domaine devient reconnu pour cette commune: ses prochaines déclarations sont publiées dès la confirmation
                $d = (string) $a['domain'];
                $store['domains'][$d] = array_values(array_unique(array_merge($store['domains'][$d] ?? [], [(int) $a['bfs']])));
            }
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
    $btnf = fn(string $op, string $label) => '<form method="post" style="margin:0 0 6px"><input type="hidden" name="key" value="' . esc($key) . '"><input type="hidden" name="id" value="' . esc($a['id']) . '"><input type="hidden" name="op" value="' . $op . '"><button type="submit">' . esc($label) . '</button></form>';
    $btn = '';
    if ($st === 'review') {
        $btn = $btnf('publish', 'Publier')
            . (!empty($a['domain']) ? $btnf('trust', 'Publier et reconnaître @' . $a['domain'] . ' pour ' . ($names[(string) $a['bfs']] ?? 'cette commune')) : '')
            . $btnf('hide', 'Refuser');
    } elseif ($st === 'published' || $st === 'hidden') {
        $btn = $btnf($st === 'published' ? 'hide' : 'show', $st === 'published' ? 'Masquer' : 'Rétablir');
    }
    $what = ($a['kind'] ?? '') === 'data' ? esc($a['title']) . ' : <strong>' . esc(str_replace('.', ',', (string) $a['value'])) . '</strong>' : '<strong>' . esc($a['title']) . '</strong>';
    $why = $st === 'review' && !empty($a['review']) ? '<br><em>À vérifier : ' . esc(implode(' ; ', array_map('strval', $a['review']))) . '</em>' : '';
    $rows .= '<tr><td>' . esc(['published' => 'Publiée', 'pending' => 'Non confirmée', 'review' => 'À vérifier', 'hidden' => 'Masquée'][$st] ?? $st) . '</td><td>' . esc($names[(string) $a['bfs']] ?? '') . '<br>' . esc($a['date']) . '</td><td>' . $what . '<br>' . esc($a['org']) . (!empty($a['domain']) ? ' (@' . esc((string) $a['domain']) . ')' : '') . '<br><a href="' . esc($a['src']) . '" rel="noopener noreferrer nofollow" target="_blank">source</a>' . (!empty($a['note']) ? '<br>' . esc((string) $a['note']) : '') . $why . '</td><td>' . $btn . '</td></tr>';
}
$store = read_store();
$doms = '';
foreach (($store['domains'] ?? []) as $d => $list) {
    $doms .= '<li>@' . esc((string) $d) . ' : ' . esc(implode(', ', array_map(fn($n) => $names[(string) $n] ?? (string) $n, (array) $list))) . '</li>';
}
$nrev = count(array_filter($store['actions'], fn($a) => ($a['status'] ?? '') === 'review'));
page('Modération', $note . '<p>' . $nrev . ' déclaration' . ($nrev > 1 ? 's' : '') . ' à vérifier. Adresses reconnues d\'office : @admin.ch pour toutes les communes, le domaine de chaque canton pour ses communes.</p>'
    . ($doms ? '<p>Domaines communaux reconnus :</p><ul>' . $doms . '</ul>' : '')
    . ($rows ? '<table><tr><th>État</th><th>Commune</th><th>Déclaration</th><th></th></tr>' . $rows . '</table>' : '<p>Aucune déclaration.</p>'));
