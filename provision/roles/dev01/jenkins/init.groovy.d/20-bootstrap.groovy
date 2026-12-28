// One-time import of accounts, credentials and build agents from bootstrap/bootstrap.json.
// The file is removed after a successful import so that secrets only live in the credential store.
import com.cloudbees.jenkins.plugins.sshcredentials.impl.BasicSSHUserPrivateKey
import com.cloudbees.plugins.credentials.CredentialsScope
import com.cloudbees.plugins.credentials.SecretBytes
import com.cloudbees.plugins.credentials.SystemCredentialsProvider
import com.cloudbees.plugins.credentials.domains.Domain
import com.cloudbees.plugins.credentials.impl.UsernamePasswordCredentialsImpl
import groovy.json.JsonSlurper
import hudson.model.Node
import hudson.model.User
import hudson.security.HudsonPrivateSecurityRealm
import hudson.slaves.DumbSlave
import hudson.slaves.JNLPLauncher
import hudson.slaves.RetentionStrategy
import hudson.tasks.Mailer
import hudson.util.Secret
import jenkins.model.Jenkins
import org.jenkinsci.plugins.plaincredentials.impl.FileCredentialsImpl
import org.jenkinsci.plugins.plaincredentials.impl.StringCredentialsImpl

def j = Jenkins.get()
def file = new File(j.getRootDir(), 'bootstrap/bootstrap.json')
if (!file.exists()) {
    return
}
def data = new JsonSlurper().parseText(file.getText('UTF-8'))

// ---- people
def realm = j.getSecurityRealm()
(data.users ?: []).each { u ->
    if (realm instanceof HudsonPrivateSecurityRealm && User.getById(u.id, false) == null) {
        def account = realm.createAccount(u.id, u.password)
        account.setFullName(u.name)
        if (u.email) {
            account.addProperty(new Mailer.UserProperty(u.email))
        }
        account.save()
    }
}

// ---- credentials (global domain)
def provider = SystemCredentialsProvider.getInstance()
def store = provider.getStore()
(data.credentials ?: []).each { c ->
    def cred
    switch (c.type) {
        case 'username_password':
            cred = new UsernamePasswordCredentialsImpl(CredentialsScope.GLOBAL, c.id, c.description, c.username, c.password)
            break
        case 'ssh_key':
            cred = new BasicSSHUserPrivateKey(CredentialsScope.GLOBAL, c.id, c.username,
                    new BasicSSHUserPrivateKey.DirectEntryPrivateKeySource(c.private_key), c.passphrase ?: '', c.description)
            break
        case 'secret_text':
            cred = new StringCredentialsImpl(CredentialsScope.GLOBAL, c.id, c.description, Secret.fromString(c.secret))
            break
        case 'secret_file':
            cred = new FileCredentialsImpl(CredentialsScope.GLOBAL, c.id, c.description, c.file_name,
                    SecretBytes.fromBytes(c.content.getBytes('UTF-8')))
            break
        default:
            println "bootstrap: unknown credential type '${c.type}' for ${c.id}"
            return
    }
    def old = provider.getCredentials().find { it.id == c.id }
    if (old != null) {
        store.updateCredentials(Domain.global(), old, cred)
    } else {
        store.addCredentials(Domain.global(), cred)
    }
}

// ---- build agents
(data.nodes ?: []).each { n ->
    if (j.getNode(n.name) == null) {
        def launcher = new JNLPLauncher(true)
        launcher.setWebSocket(true)
        def agent = new DumbSlave(n.name, n.remote_fs, launcher)
        agent.setNodeDescription(n.description ?: '')
        agent.setNumExecutors((n.executors ?: 1) as int)
        agent.setLabelString(n.labels ?: '')
        agent.setMode(Node.Mode.EXCLUSIVE)
        agent.setRetentionStrategy(new RetentionStrategy.Always())
        j.addNode(agent)
    }
}

if (data.system_message) {
    j.setSystemMessage(data.system_message)
}
j.save()

println "bootstrap: imported ${(data.credentials ?: []).size()} credential(s), ${(data.users ?: []).size()} account(s), ${(data.nodes ?: []).size()} agent(s)"
if (!file.delete()) {
    println "bootstrap: could not remove ${file}"
}
