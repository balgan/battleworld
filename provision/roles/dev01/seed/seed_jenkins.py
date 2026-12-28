#!/usr/bin/env python3
"""Prepare a Jenkins home directory before the controller starts for the first time.

    seed_jenkins.py --home <jenkins_home> --content <content/git/jenkins> --role <role dir>
                    --gitea-token-file <file> --deploy-key-file <file> [--shas <shas.json>] [--version 2.426.2]

Writes into --home:
  config.xml (only when missing), the install-state marker files, audit-trail.xml
  init.groovy.d/            from <role>/jenkins/init.groovy.d
  jobs/<job>/               config.xml, nextBuildNumber and the recorded builds (build.xml + log)
  bootstrap/bootstrap.json  accounts, credentials and agents; imported and deleted by the controller on start

Placeholders in the generated content are resolved here: the Gitea token, the deploy SSH key and the
commit hashes of the replayed repositories. Existing jobs are never overwritten, so re-running is safe.
Stdlib only.
"""
import argparse
import json
import os
import pathlib
import re
import shutil
import sys
from xml.sax.saxutils import escape as x

PH_TOKEN = "@@GITEA_TOKEN@@"
PH_KEY = "@@DEPLOY_SSH_PRIVATE_KEY@@"
SHA_RE = re.compile(r"@@SHA:([^:@]+/[^:@]+):(\d+)@@")

CONFIG_XML = """<?xml version='1.1' encoding='UTF-8'?>
<hudson>
  <disabledAdministrativeMonitors/>
  <version>%(version)s</version>
  <numExecutors>2</numExecutors>
  <mode>NORMAL</mode>
  <useSecurity>true</useSecurity>
  <authorizationStrategy class="hudson.security.FullControlOnceLoggedInAuthorizationStrategy">
    <denyAnonymousReadAccess>false</denyAnonymousReadAccess>
  </authorizationStrategy>
  <securityRealm class="hudson.security.HudsonPrivateSecurityRealm">
    <disableSignup>true</disableSignup>
    <enableCaptcha>false</enableCaptcha>
  </securityRealm>
  <disableRememberMe>false</disableRememberMe>
  <projectNamingStrategy class="jenkins.model.ProjectNamingStrategy$DefaultProjectNamingStrategy"/>
  <workspaceDir>${JENKINS_HOME}/workspace/${ITEM_FULL_NAME}</workspaceDir>
  <buildsDir>${ITEM_ROOTDIR}/builds</buildsDir>
  <jdks/>
  <viewsTabBar class="hudson.views.DefaultViewsTabBar"/>
  <myViewsTabBar class="hudson.views.DefaultMyViewsTabBar"/>
  <clouds/>
  <scmCheckoutRetryCount>0</scmCheckoutRetryCount>
  <views>
    <hudson.model.AllView>
      <owner class="hudson" reference="../../.."/>
      <name>all</name>
      <filterExecutors>false</filterExecutors>
      <filterQueue>false</filterQueue>
      <properties class="hudson.model.View$PropertyList"/>
    </hudson.model.AllView>
  </views>
  <primaryView>all</primaryView>
  <slaveAgentPort>-1</slaveAgentPort>
  <label></label>
  <crumbIssuer class="hudson.security.csrf.DefaultCrumbIssuer">
    <excludeClientIPFromCrumb>false</excludeClientIPFromCrumb>
  </crumbIssuer>
  <nodeProperties/>
  <globalNodeProperties/>
  <nodeRenameMigrationNeeded>false</nodeRenameMigrationNeeded>
</hudson>
"""


def resolve(text, token, key, shas):
    text = text.replace(PH_TOKEN, token).replace(PH_KEY, key)

    def sha(m):
        known = shas.get(m.group(1)) or []
        idx = int(m.group(2))
        return known[idx] if idx < len(known) else "0" * 40

    return SHA_RE.sub(sha, text)


def resolve_tree(node, token, key, shas):
    if isinstance(node, dict):
        return {k: resolve_tree(v, token, key, shas) for k, v in node.items()}
    if isinstance(node, list):
        return [resolve_tree(v, token, key, shas) for v in node]
    if isinstance(node, str):
        return resolve(node, token, key, shas)
    return node


def build_xml(build, version):
    """The record Jenkins itself writes for a finished freestyle build."""
    cause = build.get("cause") or {}
    if cause.get("type") == "user":
        cause_xml = ("          <hudson.model.Cause_-UserIdCause>\n            <userId>%s</userId>\n"
                     "          </hudson.model.Cause_-UserIdCause>" % x(cause.get("user_id", "")))
    else:
        cause_xml = "          <hudson.triggers.TimerTrigger_-TimerTriggerCause/>"
    actions = []
    params = build.get("parameters") or {}
    if params:
        actions.append("    <hudson.model.ParametersAction>\n      <safeParameters class=\"sorted-set\"/>\n      <parameters>")
        for name, value in params.items():
            actions.append("        <hudson.model.StringParameterValue>\n          <name>%s</name>\n          <value>%s</value>\n"
                           "        </hudson.model.StringParameterValue>" % (x(name), x(str(value))))
        actions.append("      </parameters>\n      <parameterDefinitionNames>")
        actions += ["        <string>%s</string>" % x(name) for name in params]
        actions.append("      </parameterDefinitionNames>\n    </hudson.model.ParametersAction>")
    actions.append("    <hudson.model.CauseAction>\n      <causeBag class=\"linked-hash-map\">\n        <entry>\n%s\n"
                   "          <int>1</int>\n        </entry>\n      </causeBag>\n    </hudson.model.CauseAction>" % cause_xml)
    ts = int(build["timestamp_ms"])
    return "\n".join([
        "<?xml version='1.1' encoding='UTF-8'?>", "<build>", "  <actions>"] + actions + [
        "  </actions>",
        "  <queueId>%d</queueId>" % (int(build["number"]) * 3 + 11),
        "  <timestamp>%d</timestamp>" % ts,
        "  <startTime>%d</startTime>" % (ts + 9 + int(build["number"]) % 40),
        "  <result>%s</result>" % x(build.get("result", "SUCCESS")),
        "  <duration>%d</duration>" % int(build.get("duration_ms", 1000)),
        "  <charset>UTF-8</charset>",
        "  <keepLog>false</keepLog>",
        "  <builtOn>%s</builtOn>" % x(build.get("built_on", "")),
        "  <workspace>%s</workspace>" % x(build.get("workspace", "")),
        "  <hudsonVersion>%s</hudsonVersion>" % x(version),
        "  <scm class=\"hudson.scm.NullChangeLogParser\"/>",
        "  <culprits class=\"java.util.Collections$UnmodifiableSet\">",
        "    <c class=\"sorted-set\"/>",
        "  </culprits>",
        "</build>", ""])


def write_job(home, name, src, token, key, shas, version):
    dest = home / "jobs" / name
    if (dest / "config.xml").exists():
        return False
    tmp = home / "jobs" / (".%s.partial" % name)
    if tmp.exists():
        shutil.rmtree(str(tmp))
    (tmp / "builds").mkdir(parents=True)
    (tmp / "config.xml").write_text(resolve((src / "config.xml").read_text(encoding="utf-8"), token, key, shas), encoding="utf-8")
    data = json.loads((src / "builds.json").read_text(encoding="utf-8"))
    for build in data.get("builds", []):
        bdir = tmp / "builds" / str(build["number"])
        bdir.mkdir()
        (bdir / "build.xml").write_text(build_xml(build, version), encoding="utf-8")
        (bdir / "log").write_text(resolve(build["log"], token, key, shas), encoding="utf-8")
        stamp = int(build["timestamp_ms"]) / 1000.0 + int(build.get("duration_ms", 0)) / 1000.0
        for path in (bdir / "build.xml", bdir / "log", bdir):
            os.utime(str(path), (stamp, stamp))
    (tmp / "builds" / "legacyIds").write_text("", encoding="utf-8")
    (tmp / "nextBuildNumber").write_text("%d\n" % int(data.get("next_build", 1)), encoding="utf-8")
    if dest.exists():
        shutil.rmtree(str(dest))
    os.replace(str(tmp), str(dest))
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--home", required=True)
    ap.add_argument("--content", required=True)
    ap.add_argument("--role", required=True)
    ap.add_argument("--gitea-token-file", required=True)
    ap.add_argument("--deploy-key-file", required=True)
    ap.add_argument("--shas")
    ap.add_argument("--version", default="2.426.2")
    args = ap.parse_args()
    home, content, role = pathlib.Path(args.home), pathlib.Path(args.content), pathlib.Path(args.role)
    token = pathlib.Path(args.gitea_token_file).read_text().strip()
    key = pathlib.Path(args.deploy_key_file).read_text()
    shas = json.loads(pathlib.Path(args.shas).read_text()) if args.shas and os.path.exists(args.shas) else {}

    for sub in ("init.groovy.d", "jobs", "bootstrap", "plugins"):
        (home / sub).mkdir(parents=True, exist_ok=True)
    if not (home / "config.xml").exists():
        (home / "config.xml").write_text(CONFIG_XML % {"version": args.version}, encoding="utf-8")
    for marker in ("jenkins.install.InstallUtil.lastExecVersion", "jenkins.install.UpgradeWizard.state"):
        if not (home / marker).exists():
            (home / marker).write_text(args.version, encoding="utf-8")
    if not (home / "audit-trail.xml").exists():
        shutil.copyfile(str(role / "jenkins" / "audit-trail.xml"), str(home / "audit-trail.xml"))
    for script in sorted((role / "jenkins" / "init.groovy.d").glob("*.groovy")):
        shutil.copyfile(str(script), str(home / "init.groovy.d" / script.name))

    written = 0
    for src in sorted((content / "jobs").iterdir()):
        if src.is_dir() and write_job(home, src.name, src, token, key, shas, args.version):
            written += 1

    bootstrap = resolve_tree(json.loads((content / "bootstrap.json").read_text(encoding="utf-8")), token, key, shas)
    target = home / "bootstrap" / "bootstrap.json"
    target.write_text(json.dumps(bootstrap, indent=1), encoding="utf-8")
    os.chmod(str(target), 0o600)
    os.chmod(str(home / "bootstrap"), 0o700)
    print("[jenkins-seed] %d job(s) written, %d credential(s) and %d account(s) queued for import" % (
        written, len(bootstrap.get("credentials", [])), len(bootstrap.get("users", []))), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
