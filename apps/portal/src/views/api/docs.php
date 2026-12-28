<?php
$base = $spec['servers'][0]['url'];
?>
<div class="docs">
  <div class="docs-head">
    <?= logo_svg(42) ?>
    <div><h1><?= e($spec['info']['title']) ?></h1><div class="muted">Version <?= e($spec['info']['version']) ?> &middot; OpenAPI <?= e($spec['openapi']) ?> &middot; <a href="/api/docs/openapi.json">openapi.json</a></div></div>
  </div>
  <p style="margin:14px 0 6px"><?= e($spec['info']['description']) ?></p>
  <p class="muted">Base URL <span class="mono"><?= e($base) ?></span>. Authenticate with <span class="mono">POST /auth/login</span>, then send the token as
    <span class="mono">Authorization: Bearer &lt;token&gt;</span>. Integration partners may send <span class="mono">X-API-Key</span> instead.</p>

  <div class="card" style="margin:18px 0">
    <div class="card-body">
      <label for="token">Access token for &ldquo;Try it&rdquo;</label>
      <input type="text" id="token" class="mono" placeholder="Paste a bearer token" spellcheck="false">
    </div>
  </div>

  <?php foreach ($spec['paths'] as $path => $methods): foreach ($methods as $method => $op): ?>
    <details class="endpoint">
      <summary>
        <span class="method <?= e($method) ?>"><?= e(strtoupper($method)) ?></span>
        <span class="path"><?= e($path) ?></span>
        <span class="summary"><?= e($op['summary']) ?></span>
      </summary>
      <div class="body">
        <?php if (!empty($op['security'])): ?><h4>Authorization</h4><p class="muted" style="margin:0">Bearer token required.</p><?php endif; ?>
        <?php if (!empty($op['parameters'])): ?>
          <h4>Parameters</h4>
          <table class="table table-compact"><tbody>
            <?php foreach ($op['parameters'] as $p): ?>
              <tr><td class="mono"><?= e($p['name']) ?></td><td><?= e($p['in']) ?></td><td><?= e($p['schema']['type']) ?></td><td><?= !empty($p['required']) ? 'required' : 'optional' ?></td></tr>
            <?php endforeach; ?>
          </tbody></table>
        <?php endif; ?>
        <?php if (!empty($op['requestBody'])): ?>
          <h4>Request body</h4>
          <pre><?= e(json_encode($op['requestBody']['content']['application/json']['example'], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES)) ?></pre>
        <?php endif; ?>
        <?php foreach ($op['responses'] as $code => $response): ?>
          <h4>Response <?= e($code) ?> &middot; <?= e($response['description']) ?></h4>
          <pre><?= e(json_encode($response['content']['application/json']['example'], JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES)) ?></pre>
        <?php endforeach; ?>
        <h4>Try it</h4>
        <div class="try" data-method="<?= e(strtoupper($method)) ?>" data-path="<?= e($path) ?>">
          <?php if (strpos($path, '{id}') !== false): ?><input type="text" class="try-id mono" placeholder="id" value="<?= isset($op['parameters'][0]['example']) ? e($op['parameters'][0]['example']) : '' ?>" style="max-width:120px"><?php endif; ?>
          <?php if (!empty($op['requestBody'])): ?><input type="text" class="try-body mono" value="<?= e(json_encode($op['requestBody']['content']['application/json']['example'])) ?>"><?php endif; ?>
          <button class="btn sm" type="button">Send</button>
        </div>
        <pre class="try-out" style="margin-top:10px;display:none"></pre>
      </div>
    </details>
  <?php endforeach; endforeach; ?>

  <p class="muted" style="margin-top:24px">&copy; <?= date('Y') ?> <?= e(site('company.legal_name', site('company.name'))) ?> &middot; Questions: <?= e(site('company.emails.support')) ?> &middot; <a href="/login">Back to the portal</a></p>
</div>
<script>
(function () {
  var base = <?= json_encode($base) ?>;
  var tokenInput = document.getElementById('token');
  Array.prototype.forEach.call(document.querySelectorAll('.try'), function (box) {
    box.querySelector('button').addEventListener('click', function () {
      var out = box.parentNode.querySelector('.try-out');
      var path = box.getAttribute('data-path');
      var idInput = box.querySelector('.try-id');
      if (idInput) { path = path.replace('{id}', encodeURIComponent(idInput.value)); }
      var options = { method: box.getAttribute('data-method'), headers: {} };
      if (tokenInput.value) { options.headers['Authorization'] = 'Bearer ' + tokenInput.value.trim(); }
      var bodyInput = box.querySelector('.try-body');
      if (bodyInput) { options.headers['Content-Type'] = 'application/json'; options.body = bodyInput.value; }
      out.style.display = 'block';
      out.textContent = 'Sending...';
      fetch(base.replace(/^https?:\/\/[^\/]+/, '') + path, options).then(function (res) {
        return res.text().then(function (text) {
          var pretty = text;
          try {
            var parsed = JSON.parse(text);
            pretty = JSON.stringify(parsed, null, 2);
            if (parsed.token) { tokenInput.value = parsed.token; }
          } catch (e) {}
          out.textContent = 'HTTP ' + res.status + '\n\n' + pretty;
        });
      }).catch(function (err) { out.textContent = String(err); });
    });
  });
})();
</script>
