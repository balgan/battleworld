// Local user database and authorisation.
// Runs on every controller start. Safe to re-run: existing accounts are left alone.
import hudson.model.User
import hudson.security.FullControlOnceLoggedInAuthorizationStrategy
import hudson.security.HudsonPrivateSecurityRealm
import jenkins.install.InstallState
import jenkins.model.Jenkins
import jenkins.model.JenkinsLocationConfiguration

def j = Jenkins.get()
def env = System.getenv()
def adminUser = env['JENKINS_ADMIN_USER'] ?: 'admin'
def adminPass = env['JENKINS_ADMIN_PASSWORD'] ?: 'admin'

def realm = j.getSecurityRealm()
if (!(realm instanceof HudsonPrivateSecurityRealm)) {
    realm = new HudsonPrivateSecurityRealm(false)
    j.setSecurityRealm(realm)
}
if (User.getById(adminUser, false) == null) {
    def u = realm.createAccount(adminUser, adminPass)
    u.setFullName('Jenkins Admin')
    u.save()
    println "security: created local account '${adminUser}'"
}

// Everybody on the office network may look at the dashboard, signed-in users may do everything.
def strategy = new FullControlOnceLoggedInAuthorizationStrategy()
strategy.setAllowAnonymousRead(true)
j.setAuthorizationStrategy(strategy)

def url = env['JENKINS_PUBLIC_URL']
if (url) {
    def loc = JenkinsLocationConfiguration.get()
    if (loc.getUrl() != url) {
        loc.setUrl(url)
    }
    if (env['JENKINS_ADMIN_EMAIL']) {
        loc.setAdminAddress(env['JENKINS_ADMIN_EMAIL'])
    }
    loc.save()
}

if (!j.getInstallState().isSetupComplete()) {
    j.setInstallState(InstallState.INITIAL_SETUP_COMPLETED)
}
j.save()
