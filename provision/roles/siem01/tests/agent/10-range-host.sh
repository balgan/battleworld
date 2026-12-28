#!/bin/bash
# Test only. Makes the stock wazuh-agent container look like a Linux host of the range: the same file
# integrity settings that provision/linux/common/telemetry.sh appends to the agent's ossec.conf, and the
# directories the test writes to. Run by the agent image before the agent starts (/entrypoint-scripts).
mkdir -p /var/www/portal/public/uploads /root/.ssh /etc/apache2 /etc/cron.d
echo "ServerName web01" >/etc/apache2/apache2.conf
if ! grep -q 'battleworld-fim' /var/ossec/etc/ossec.conf; then
  cat >>/var/ossec/etc/ossec.conf <<'XML'
<!-- battleworld-fim -->
<ossec_config>
  <syscheck>
    <frequency>600</frequency>
    <directories realtime="yes" check_all="yes" report_changes="yes">/etc/cron.d,/etc/sudoers.d,/root/.ssh,/var/www,/opt</directories>
    <directories realtime="yes" check_all="yes">/tmp,/dev/shm,/home</directories>
  </syscheck>
</ossec_config>
XML
fi
