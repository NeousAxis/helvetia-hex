<?php
// Helvetia Hex: retrait d'une action par son déclarant (lien reçu par e-mail, confirmé par un bouton).
declare(strict_types=1);
require __DIR__ . '/lib.php';

$post = ($_SERVER['REQUEST_METHOD'] ?? 'GET') === 'POST';
$id = (string) ($post ? ($_POST['id'] ?? '') : ($_GET['id'] ?? ''));
$t = (string) ($post ? ($_POST['t'] ?? '') : ($_GET['t'] ?? ''));
if (!preg_match('/^[a-f0-9]{16}$/', $id) || !preg_match('/^[a-f0-9]{48}$/', $t)) {
    page('Lien invalide', '<p>Ce lien de retrait est incomplet. Copiez-le en entier depuis l\'e-mail.</p>', 400);
}
$a = null;
foreach (read_store()['actions'] as $x) {
    if (($x['id'] ?? '') === $id) {
        $a = $x;
    }
}
if (!$a || ($a['status'] ?? '') === 'removed' || !hash_equals($a['remove_hash'] ?? '', hsh('r:' . $t))) {
    page('Lien inactif', '<p>Cette déclaration a déjà été retirée, ou le lien n\'est pas valable.</p>', 404);
}
$name = communes()[(string) $a['bfs']] ?? '';
$summary = '<div class="card"><strong>' . esc($a['title']) . '</strong><br>' . esc($name) . ', ' . esc($a['date']) . '</div>';
if (!$post) {
    page('Retirer la déclaration', $summary . '<form method="post"><input type="hidden" name="id" value="' . esc($id) . '"><input type="hidden" name="t" value="' . esc($t) . '"><button type="submit">Retirer de la carte</button></form>');
}
$ok = with_store(function (array &$store) use ($id, $t) {
    $i = find_action($store, $id);
    if ($i === null || !hash_equals($store['actions'][$i]['remove_hash'] ?? '', hsh('r:' . $t))) {
        return false;
    }
    $store['actions'][$i]['status'] = 'removed';
    $store['actions'][$i]['removed_at'] = gmdate('c');
    unset($store['actions'][$i]['confirm_hash']);
    return true;
});
page($ok ? 'Déclaration retirée' : 'Lien inactif', $ok ? '<p>La déclaration n\'apparaît plus sur la carte.</p>' : '<p>Le lien n\'est pas valable.</p>');
