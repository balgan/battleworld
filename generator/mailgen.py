"""Mail content for the range's mail server (mail01): one mailbox per employee plus shared mailboxes, pre-filled
with believable corporate mail.

    from generator import mailgen
    mailgen.build(co, builder, out_dir)                 # called by the bundle builder
    python3 -m generator.mailgen build/sample/company.json build/sample/mail   # stand-alone, for testing

Output (see README.txt written next to it): accounts.tsv, aliases.tsv, identities.tsv, index.tsv, sensitive.json and
messages/<email>/<Folder>/<nnnn>.eml.

Everything is derived from random.Random(seed + 101), never from builder.rng, so the same company always gets the
same mail. Every external sender or recipient lives under the reserved .example TLD. Stdlib only, Python 3.8+.
"""
import datetime as dt
import gzip
import hashlib
import json
import pathlib
import random
import re
import shutil
import sys
import textwrap
from email.message import EmailMessage
from email.policy import EmailPolicy
from email.utils import format_datetime, formataddr

try:
    from . import pools
except ImportError:  # executed as a plain script
    import pools

POLICY = EmailPolicy(linesep="\n", max_line_length=78, utf8=False)
WINDOW_DAYS = 118
SHARED = [
    ("info", "{co}", (48, 70)), ("support", "{co} Support", (75, 110)), ("careers", "{co} Careers", (42, 65)),
    ("helpdesk", "{co} IT Help Desk", (85, 118)), ("billing", "{co} Billing", (42, 68)),
    ("security", "{co} Security", (40, 58)), ("postmaster", "Postmaster", (40, 60)),
]
STD_OFFSET = {s: -5 for s in "CT DE FL GA IN KY MA MD ME MI NC NH NJ NY OH PA RI SC VA VT WV DC".split()}
STD_OFFSET.update({s: -6 for s in "AL AR IA IL KS LA MN MO MS ND NE OK SD TN TX WI".split()})
STD_OFFSET.update({s: -7 for s in "AZ CO ID MT NM UT WY".split()})
STD_OFFSET.update({s: -8 for s in "CA NV OR WA".split()})
STD_OFFSET.update({"AK": -9, "HI": -10})
DISCLAIMER = ("CONFIDENTIALITY NOTICE: This email and any attachments are intended only for the named recipient(s) "
              "and may contain confidential or privileged information. If you received it in error, please notify "
              "the sender and delete it.")
UA = {
    "rc": ("User-Agent", "Roundcube Webmail/1.6.10"),
    "tb": ("User-Agent", "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:115.0) Gecko/20100101 Thunderbird/115.14.0"),
    "ol": ("X-Mailer", "Microsoft Outlook 16.0"),
    "ios": ("X-Mailer", "iPhone Mail (21G93)"),
    "gw": ("X-Mailer", "MailGateway 4.2"),
}
VENDORS = [
    ("office", "Keystone Office Supply", "office supplies", "Account Representative"),
    ("copier", "Meridian Document Systems", "the copier lease and service contract", "Service Coordinator"),
    ("telecom", "Lakeshore Fiber & Voice", "internet and phone service", "Business Account Manager"),
    ("cleaning", "Brightwater Janitorial Services", "nightly cleaning", "Operations Manager"),
    ("reseller", "Ironwood Technology Partners", "hardware and software licensing", "Account Executive"),
    ("alarm", "Sentinel Ridge Security Systems", "alarm monitoring and badge access", "Customer Success Manager"),
    ("benefits", "Crestview Benefits Group", "benefits brokerage", "Senior Benefits Consultant"),
    ("insurance", "Anchorpoint Specialty Insurance", "cyber and professional liability coverage", "Underwriting Associate"),
    ("legal", "Stonebridge Fairmont LLP", "outside counsel", "Partner"),
    ("audit", "Oakhurst Whitfield CPAs", "the annual financial statement audit", "Audit Senior Manager"),
    ("bank", "Northfield Commerce Bank", "treasury and commercial banking", "Treasury Management Officer"),
    ("hvac", "Tri-County Mechanical", "HVAC maintenance", "Service Dispatcher"),
    ("catering", "Maplewood Catering Co.", "catering", "Events Coordinator"),
    ("shred", "Redstone Secure Shredding", "document destruction", "Route Supervisor"),
    ("staffing", "Summit Staffing Group", "temporary staffing", "Client Services Manager"),
    ("secfirm", "Granite Peak Security Consulting", "penetration testing and security assessments", "Principal Consultant"),
    ("backup", "VaultLine Data Protection", "backup software licensing and support", "Renewals Specialist"),
    ("travel", "Compass Corporate Travel", "travel booking", "Travel Advisor"),
    ("payrollco", "Cornerstone Payroll Services", "payroll processing", "Client Support Specialist"),
    ("water", "Clearwater Springs Delivery", "water and coffee service", "Customer Care"),
]
VENDOR_BY_ROLE = {
    "it": ["reseller", "telecom", "backup", "secfirm", "copier", "lob", "alarm"],
    "fin": ["bank", "audit", "payrollco", "insurance", "office"],
    "hr": ["benefits", "staffing", "payrollco", "catering"],
    "fac": ["hvac", "cleaning", "alarm", "shred", "water", "copier"],
    "exec": ["legal", "audit", "bank", "insurance", "travel", "partner"],
    "any": ["office", "catering", "partner", "partner", "travel", "lob"],
}
ROOMS = ["the 2nd floor conference room", "Conference Room A", "Conference Room B", "the boardroom",
         "the training room", "the small huddle room", "the Maple room"]
TIMES = ["8:30 am", "9:00 am", "9:30 am", "10:00 am", "10:30 am", "11:00 am", "1:00 pm", "1:30 pm", "2:00 pm",
         "2:30 pm", "3:00 pm", "3:30 pm", "4:00 pm"]
PROJECTS = ["the {lob} upgrade", "the {office} office refresh", "year-end close", "the {intranet} redesign",
            "the phone system replacement", "the {cust_sing} satisfaction survey", "next year's budget",
            "the policy manual update", "the {portal} relaunch", "the onboarding revamp",
            "the vendor consolidation review", "the records retention cleanup", "the {quarter} business review"]
STATUS = ["Waiting on a revised quote from {vendor}; they promised it by {day}.",
          "Two items left on the punch list, both small.",
          "Training on the new process is booked for {day2}.",
          "Caught up on the backlog from last week.",
          "Still short-handed on {day2}, but it's covered.",
          "The draft procedure is with {colleague} for review.",
          "The {lob} report is finally reconciling after the fix IT put in.",
          "Got sign-off from {colleague} on the revised checklist.",
          "{vendor} pushed their site visit again - now {day3}.",
          "The numbers for {month} are in the shared folder."]

# ---------------------------------------------------------------------------------------------------------------
# Two-person threads. "a" is the mailbox being filled, "b" is resolved from `who`. Each message is "<speaker>|text".
# `only` restricts who "a" can be: exec, it, mgr (has reports), line (industry departments), fin, hrd.
T2 = [
    dict(k="pto", who="mgr", cat="hr", subj=["PTO request: {d1} - {d2}", "Time off {d1} through {d2}", "Vacation days in {month2}"], m=[
        "a|I'd like to take {d1} through {d2} off. {colleague} has agreed to cover for me while I'm out, and I'll make sure everything open is handed over before I leave. I've entered it in the HR system too - let me know if you need anything else from me.",
        "b|Approved. Thanks for lining up coverage ahead of time. Please add it to the team calendar and set your out-of-office before you go.",
        "a|Done. Thank you!"]),
    dict(k="1on1", who="mgr", subj=["Can we move our 1:1?", "Reschedule {day} 1:1", "1:1 this week"], m=[
        "a|Something has come up {day} afternoon and I won't be able to make our 1:1. Could we move it to {day2} at {time}? If that doesn't work I'm open most of {day3} morning.",
        "b|{day2} at {time} works. I'll move the invite.",
        "a|Perfect, see you then."]),
    dict(k="status", who="mgr", subj=["Weekly update", "Status update - week of {d0}", "Quick update on {project}"], m=[
        "a|Quick update for the week:\n\n- {Project}: on track. {status1}\n- {status2}\n- {status3}\n\nNothing is blocked right now. I'll flag it if that changes before {day}.",
        "b|Thanks, this is helpful. On the second point, let's talk {day} - I'd like to understand what it does to the timeline before we commit to anything.",
        "a|Sure. I'll bring the numbers."]),
    dict(k="sick", who="mgr", cat="hr", subj=["Out sick today", "Not coming in today", "Sick day"], m=[
        "a|I woke up with a fever and I'm going to stay home today. {colleague} knows where things stand on my open items. I'll check email this afternoon if I'm up to it and should be back {day}.",
        "b|Feel better. Don't worry about email - we'll manage. See you {day}."]),
    dict(k="training", who="mgr", subj=["Training request: {course}", "Request to attend {course}"], m=[
        "a|I'd like to attend {course} on {d1}. Registration is {amt} and it counts toward my continuing education hours. It lines up well with {project}, and I'd be happy to share what I learn with the team afterwards. Would you be willing to approve it?",
        "b|Yes, good idea. Put the registration on your expense report and code it to training. Please remind me the week before so I can plan around you being out.",
        "a|Will do. Thanks for supporting it."]),
    dict(k="review", who="report", cat="hr", only="mgr", subj=["Annual review - scheduling", "Your performance review", "Review conversation"], m=[
        "a|It's review season. I've finished my part of your form and HR needs your self-assessment by {d1}. Can you get that into the HR system this week? I'd like to sit down for an hour on {day2} or {day3} - whichever is better for you.",
        "b|Self-assessment is submitted. {day2} at {time} would be great.",
        "a|Booked. Nothing to prepare beyond what you've already written."]),
    dict(k="kudos", who="report", only="mgr", subj=["Nice work on {project}", "Thank you", "Great job this week"], m=[
        "a|I wanted to say thank you for the way you handled {project} this week. {colleague} told me it would not have come together without you, and I agree. It did not go unnoticed.",
        "b|That means a lot, thank you. It really was a team effort."]),
    dict(k="ot", who="mgr", cat="hr", subj=["Overtime approval for this week", "OT request"], m=[
        "a|We're behind after being short two people last week. To catch up before {day} I'd need roughly {n_small} hours of overtime across {day} and {day2}. Are you OK approving that, or would you rather we let the lower-priority items slide?",
        "b|Approved for up to {n_small} hours. Please note it on your timesheet so payroll doesn't kick it back.",
        "a|Thanks. I'll note it."]),
    dict(k="mistake", who="mgr", subj=["Heads up - error in {doc}", "Correction needed: {doc}"], m=[
        "a|I found an error in {doc} that went out last week - one of the figures was pulled from the wrong period. It's corrected in the copy on the {share} share now ({docpath}). I don't think anyone has acted on the old version yet, but I wanted you to hear it from me first.",
        "b|Thanks for catching it and for telling me straight away. Please send the corrected version to everyone who received the original, with a one-line note about what changed.",
        "a|Sent just now."]),
    dict(k="doc", who="peer", subj=["Latest version of {doc}?", "Where does {doc} live now?", "{doc}"], m=[
        "a|Do you know where the current version of {doc} is? The copy I have is from last quarter and I'm fairly sure it has been updated since.",
        "b|It's on the {share} share: {docpath}\n\nI updated it on {day0}. The old one in the archive folder is out of date, so please don't use that.",
        "a|Found it. Thanks!"]),
    dict(k="cover", who="peer", subj=["Can you cover for me {day}?", "Coverage {day} afternoon", "Swap {day}?"], m=[
        "a|Any chance you could cover for me {day} afternoon? I have an appointment I can't move. Happy to return the favor - I can take your {day3} if that helps.",
        "b|Sure, I can do that. I'll take you up on {day3}.",
        "a|You're the best. Thank you."]),
    dict(k="lunch", who="peer", cat="personal", subj=["Lunch {day}?", "Lunch?", "Coffee {day}?"], m=[
        "a|A few of us are going to that new place on the corner {day} around noon. Want to join?",
        "b|I'm in. Meet at the front desk at 11:50?",
        "a|See you there."]),
    dict(k="howto", who="peer", subj=["Quick {lob} question", "How do I do this in {lob}?", "{lob} - stuck"], m=[
        "a|Quick question. In {lob}, how do you reopen a record after it has been closed out? I can see it but everything is greyed out and I need to correct one field.",
        "b|You need to change the status back first - it's under the Actions menu, not on the record itself. If the option isn't there you don't have the right role and will have to ask your supervisor or the help desk to do it.",
        "a|That was it. I'd never have found that menu."]),
    dict(k="handoff", who="peer", subj=["Handoff notes while I'm out", "Coverage notes {d1} - {d2}"], m=[
        "a|I'm out {d1} through {d2}. Here is what's open:\n\n- {status1}\n- {status2}\n- Anything from {vendor} can wait until I'm back unless they say it's urgent.\n\nEverything else is in the tracker. Call my cell if something is on fire.",
        "b|Got it. Enjoy the time off - we'll keep things moving."]),
    dict(k="second", who="peer", subj=["Second pair of eyes on {doc}?", "Can you review this before it goes out?"], m=[
        "a|Would you mind reading through my draft of {doc} before I send it up? I've been staring at it too long. It's saved here: {docpath}",
        "b|Read it. Two small things: the dates in the summary don't match the table, and I'd move the recommendation to the top. Otherwise it reads well.",
        "a|Both fixed. Thank you."]),
    dict(k="notes", who="peer", cc="mgr", subj=["Notes from today's meeting on {project}", "Meeting notes - {project}"], m=[
        "a|Notes from this morning so we have them in writing:\n\n1. {status1}\n2. {status2}\n3. Next check-in is {day2} at {time} in {room}.\n\nShout if I missed anything.",
        "b|That matches my notes. One addition: we agreed {colleague} owns the follow-up with {vendor}."]),
    dict(k="paystub", who="payroll", cat="hr", subj=["Question about my last paycheck", "Paycheck question", "Deduction on my pay stub"], m=[
        "a|My net pay on the last check was about {amt} lower than usual and I can't work out why from the stub. Could you take a look when you have a minute?",
        "b|I looked at it. The difference is the benefits deduction - your new elections took effect this pay period, and there was a one-time catch-up for the period that was missed. From the next check on you'll see the regular amount.",
        "a|That makes sense. Thanks for explaining."]),
    dict(k="benefits", who="hr", cat="hr", subj=["Adding a dependent", "Benefits question", "Change to my 401(k) contribution"], m=[
        "a|I need to make a change to my benefits outside of open enrollment - we've had a change at home. What do you need from me, and is there a deadline?",
        "b|Congratulations, or condolences, as the case may be! You have 30 days from the event. Fill in the change form on {intranet} under HR > Benefits and send me the supporting document. I'll take care of the carrier side.",
        "a|Form is submitted. Thank you."]),
    dict(k="verify", who="hr", cat="hr", subj=["Employment verification letter", "Verification of employment"], m=[
        "a|We're refinancing and the lender wants a letter confirming my employment and start date. Is that something HR can provide? They'd like it by {d1} if possible.",
        "b|Yes. I'll have a signed letter for you by {day}. It will confirm your title, start date and employment status. If they also want salary we need your written OK first - just reply to this email saying so.",
        "a|Yes, please include salary. Thank you!"]),
    dict(k="referral", who="recruiter", cat="hr", subj=["Referral for the {job} opening", "Someone for {job}"], m=[
        "a|I saw we have an opening for {job}. A former colleague of mine would be a strong fit and is quietly looking. Is the referral bonus still on offer, and how should they apply?",
        "b|Yes, still on offer and paid after 90 days. Have them apply through the careers page or email careers@{domain}, and ask them to put your name in the referral field so it's tracked.",
        "a|Passed it along. Thanks."]),
    dict(k="invoice", who="ap", cat="finance", only="mgr", subj=["Invoice approval needed: {vendor} {inv} ({amt_big})", "Approval needed - {vendor} invoice {inv}"], m=[
        "b|We received invoice {inv} from {vendor} for {vendor_what}. It is coded to your cost center ({ccode}) and is over my signing limit, so I need your OK before I can release it.\n\n  Amount:  {amt_big}\n  PO:      {po}\n  Terms:   Net 30, due {d1}\n\nA reply saying approved is all I need.",
        "a|That's ours and the amount matches the quote. Approved.",
        "b|Thanks. It's scheduled for {day}'s payment run."]),
    dict(k="expense", who="ap", cat="finance", subj=["Missing receipt on expense report {exp}", "Expense report {exp} - one question"], m=[
        "b|I'm processing expense report {exp} and there is no receipt attached for the {amt} line dated {day0}. Anything over $25 needs one. Can you add it to the report or send it to me directly?",
        "a|Sorry about that - I've attached it to the report now. It was the parking at the conference.",
        "b|Got it. The report is approved and will be in the next reimbursement run."]),
    dict(k="po", who="ap", cat="finance", only="mgr", subj=["Need a PO for {vendor}", "New vendor setup: {vendor}"], m=[
        "a|I need a purchase order raised for {vendor} - {vendor_what}, {amt_big} for the year. The quote is saved on the {share} share. They are a new vendor for us, so tell me what you need to set them up.",
        "b|For a new vendor I need their W-9 and the ACH enrollment form, both signed. Once those are in I can issue the PO the same day. The forms are on {intranet} under Finance > Forms.",
        "a|I've asked them for both. Will forward when I have them."]),
    dict(k="budget", who="controller", cat="finance", only="mgr", subj=["{month} budget variance - {dept}", "{dept}: over budget on supplies in {month}"], m=[
        "b|{dept} came in {pct}% over budget for {month}, mostly in supplies and outside services. Before I write it up for the monthly package, is there anything I should know - timing, a one-off, or something that will keep recurring?",
        "a|Mostly timing. We paid the annual {vendor} renewal in {month} instead of spreading it, and there was one emergency repair. It should come back into line next month.",
        "b|That's what I guessed. I'll note it as timing in the package."]),
    dict(k="badge", who="fac", subj=["Badge not working at the side door", "Badge access", "My badge stopped working"], m=[
        "a|My badge stopped opening the side entrance yesterday. The front door still works. Could you take a look or tell me who to ask?",
        "b|The reader on that door was replaced on {day0} and a handful of badges didn't carry over. I've re-added yours - give it ten minutes and try again.",
        "a|Works now. Thanks."]),
    dict(k="hvac", who="fac", subj=["It's freezing on our side of the floor", "Temperature in {room}", "HVAC"], m=[
        "a|Is there anything that can be done about the temperature on our side? It has been noticeably cold since {day0} and people are sitting in their coats.",
        "b|I've put in a call to {vendor}. They think it's a stuck damper and can have someone here {day}. In the meantime I can bring over a couple of space heaters if you want them.",
        "a|Yes please. Thank you."]),
    dict(k="escal", who="mgr", cat="customer", only="line", subj=["Escalation: {cust} ({id_label} {cust_no})", "{cust} - unhappy, needs a call back", "Complaint from {cust}"], m=[
        "a|{cust} ({id_label} {cust_no}) called again this morning about \"{topic}\". This is the third contact this month and they are understandably frustrated. I've apologized and documented everything in {lob}, but I think they need to hear from a manager. Their number is {cust_phone}.",
        "b|Thanks for the detail. I'll call them before the end of the day. Please make sure the notes in {lob} are complete so I'm not asking them to repeat themselves.",
        "a|Notes are complete. Thank you for taking it."]),
    dict(k="take", who="peer", cat="customer", only="line", subj=["Can you take this one? {cust}", "{cust} - {topic}"], m=[
        "a|I'm buried today. Could you pick up the request from {cust} ({id_label} {cust_no})? It's about \"{topic}\" and came in through {portal}. Everything I have is in the record.",
        "b|Yes, I'll take it. I'll reply to them in {portal} this afternoon.",
        "a|Thank you. I owe you one."]),
    dict(k="datareq", who="other", subj=["Numbers for {project}", "Data request for {project}", "Quick request"], m=[
        "a|I'm pulling together the summary for {project} and need last month's figures from your team. Nothing fancy - totals by week would do. Is {day} realistic?",
        "b|{day} is fine. Do you want it in the same layout as last time, or has the template changed?",
        "a|Same layout. Thanks - that saves me chasing it."]),
    dict(k="process", who="other", subj=["Heads up: change to how we handle {topic_l}", "Process change starting {d1}"], m=[
        "a|Starting {d1} we're changing how we handle {topic_l}. The short version: requests will come to our team first, and we'll pass on only what needs your input. I've written it up and saved it here: {docpath}\n\nCan you share with your team and let me know if anything in it will not work for you?",
        "b|Read it. It should work, but the cutoff time is tight for us on {day}s. Can it move by an hour?",
        "a|Yes, we can do that. I'll update the write-up."]),
    dict(k="newhire", who="hr", cat="hr", only="mgr", subj=["Onboarding plan for the new {job}", "New hire paperwork"], m=[
        "b|Your new hire's offer is signed and the background check is back clear. Start date is {d1}. I need two things from you: who their buddy will be for the first two weeks, and which systems they need on day one so I can put the request in to IT.",
        "a|Great news. {colleague} will be the buddy. For systems: email, {lob}, the {share} share and {intranet}. Same as the rest of the team.",
        "b|Thanks. I've sent the access request to the help desk. Orientation is at 9:00 on the first day."]),
    dict(k="access", who="helpdesk", cat="it", only="mgr", subj=["Access request: {share} share for {colleague}", "{lob} access for {colleague}"], m=[
        "a|{colleague} needs access to the {share} share and the matching role in {lob} for the work they're picking up on {project}. I approve. Can this be done by {day}?",
        "b|Done. I've added them to the {share} group in AD and matched the {lob} role to yours. They'll need to sign out and back in for the drive to appear.",
        "a|Thank you for the quick turnaround."]),
    # ---- executives
    dict(k="x_board", who="exec", only="exec", subj=["Board deck - {quarter} draft", "{quarter} board materials", "Board meeting prep"], m=[
        "a|The first draft of the {quarter} board deck is on the Executive share. Your section is a placeholder from last quarter - please update the numbers and commentary by {day2}. The board wants more on {project} this time and less operational detail.",
        "b|I'll have my slides in by {day2}. Do we want to show the downside case, or only the plan?",
        "a|Show both. They will ask anyway, and I'd rather it comes from us."]),
    dict(k="x_kpi", who="cfo", only="exec", cat="finance", subj=["{month} numbers", "{month} flash results", "Preliminary {month} results"], m=[
        "b|Preliminary {month} results:\n\n  Revenue:           {rev} (budget {rev_bud})\n  Operating margin:  {margin}%\n  Days cash on hand: {dcoh}\n  Open headcount:    {n_small}\n\nRevenue is soft against budget, mostly volume. Expenses are in line apart from temporary labor. Full package on {day2}.",
        "a|Thanks. What is driving the labor variance, and does it continue into next month?",
        "b|Agency staff covering open positions. It continues until we fill them - HR has offers out on two."]),
    dict(k="x_offsite", who="assistant", only="exec", subj=["Leadership offsite logistics", "Offsite on {d1}", "Agenda for the leadership offsite"], m=[
        "b|For the leadership offsite on {d1}: the room is confirmed from 8:30 to 4:00, lunch is ordered from {vendor}, and I have dietary notes from everyone except two people. Do you want me to print the pre-read or send it electronically?",
        "a|Electronic is fine. Please make sure the financial pre-read goes only to the leadership team and is not put on the shared calendar invite.",
        "b|Understood. I'll send it separately the evening before."]),
    dict(k="x_headcount", who="exec", only="exec", cat="hr", subj=["Headcount requests for next year", "Hiring plan - please keep confidential"], m=[
        "a|Before the budget is locked I need each of you to rank your open and requested positions. We can fund roughly half of what has been asked for. Please do not discuss this with your teams yet - nothing is decided and I don't want rumors.",
        "b|Understood. I can live with deferring two of mine if the {job} role stays in. That one is hurting us every week it's open.",
        "a|Noted. Let's settle it on {day}."]),
    dict(k="x_lease", who="cfo", only="exec", cat="finance", subj=["{office} lease renewal", "Lease terms - {office}"], m=[
        "b|The landlord for {office} came back with a five-year renewal at a {pct}% increase, plus they want us to take on the HVAC maintenance. Counsel thinks we can get them down if we commit to seven years. I need a decision on direction before {d1}.",
        "a|Seven years is a long time given how the footprint might change. Ask for five with an option to extend, and push back hard on the HVAC.",
        "b|Agreed. I'll have {vendor} send the counter."]),
    dict(k="x_partner", who="exec", only="exec", subj=["Renewal terms - {partner}", "{partner}: where we landed"], m=[
        "a|I spoke with our contact at {partner} this morning. They want to renew on the current terms for another two years. I think we have room to ask for more, given the volume we send them. Do you see a problem if I push?",
        "b|No problem from my side, as long as we don't put the relationship at risk before {quarter} closes. I'd want the service levels in writing this time.",
        "a|Fair. I'll ask for both and see what comes back."]),
    dict(k="x_travel", who="assistant", only="exec", subj=["Travel for the conference on {d1}", "Itinerary - {d1}"], m=[
        "b|I've booked your travel for {d1}: out on the early flight, back the following evening, and the hotel is the conference property. The confirmation numbers are in your calendar entry. Do you want a car booked or will you use the shuttle?",
        "a|Shuttle is fine. Please move my {day} 1:1s to the following week.",
        "b|Done - both are moved and everyone has accepted."]),
    dict(k="x_audit", who="cfo", only="exec", cat="finance", subj=["Audit committee prep", "Auditor findings - draft"], m=[
        "b|The auditors sent their draft management letter. Two comments: segregation of duties in accounts payable, and user access reviews not being performed for {lob}. Neither is a material weakness, but both will be in the letter. I'd like to show the committee a remediation date for each.",
        "a|Agreed. Get dates from IT for the access review and let's make sure we actually hit them this time.",
        "b|Will do. I'll have a draft response by {day2}."]),
    # ---- IT
    dict(k="i_patch", who="itlead", only="it", cat="it", subj=["Patch window {day} night", "Server patching - {month}", "Change request: monthly patching"], m=[
        "a|I'd like to patch the member servers {day} night, 10pm to 1am. Order: {host1} first, then {host2}, domain controller last. {lob} will be unavailable for about 40 minutes. The vendor still hasn't certified the newest cumulative update for the application server, so I'm skipping that one again.",
        "b|Approved for everything except the domain controller - leave that until we have a tested backup of it. Send the all-staff notice by Thursday.",
        "a|Understood. Notice is drafted and will go out tomorrow."]),
    dict(k="i_backup", who="itlead", only="it", cat="it", subj=["{host1} nightly backup failed again", "Backup failures this week"], m=[
        "a|The nightly job on {host1} failed three nights running. Same error each time - the job account couldn't log on. It has run clean since I re-entered the credentials in the scheduled task, but I don't have a good explanation for why it broke.",
        "b|Was anything changed on the service accounts last week? I'd rather know the cause than just see it working again. Also - when did we last test a restore?",
        "a|Nothing I'm aware of. Last full restore test was over a year ago. I'll put one on the calendar for {month2}."]),
    dict(k="i_fw", who="itlead", only="it", cat="it", subj=["Firewall change request: vendor support access", "Firewall rule for {vendor}"], m=[
        "a|{vendor} is asking for remote access to {host2} for the upgrade. They want RDP opened from their support range. I'd rather they came in through the VPN with a named account. Which do you want?",
        "b|VPN with a named account, time-limited, and disabled when the work is signed off. No inbound RDP from the internet under any circumstances.",
        "a|Agreed. I'll set it up that way."]),
    dict(k="i_license", who="itlead", only="it", cat="it", subj=["{lob} license true-up", "Renewal quote from {vendor}"], m=[
        "a|The {lob} true-up came in at {amt_big} - we're {n_small} users over what we're licensed for. Half of those are accounts for people who have left. If I disable the stale ones first we can get under the next tier.",
        "b|Do that before we sign anything. And send me the list of stale accounts - HR should have told us about those when people left.",
        "a|List is on the IT share under Audits. Disabling them {day}."]),
    dict(k="i_mfa", who="itlead", only="it", cat="it", subj=["MFA rollout plan", "MFA for webmail and VPN"], m=[
        "b|Where are we on MFA? It was in last year's plan and it's going to come up again at budget time.",
        "a|Honestly, nowhere. Webmail and VPN are still password-only. I have a quote from {vendor} and a rollout plan, but the pilot was postponed twice because of the {lob} upgrade. I could start with IT and the executives in {month2} if you can get the licenses approved.",
        "b|Send me the quote. I'll take it to finance this week."]),
    dict(k="i_oncall", who="it", only="it", cat="it", subj=["On-call for {month2}", "On-call swap"], m=[
        "a|I've drafted the on-call rota for {month2}. You have the first and third weeks. Can you swap the third with me? I'm away from {d1}.",
        "b|That works. I'll take your second week instead.",
        "a|Updated. The rota is on the IT share."]),
    dict(k="i_decom", who="it", only="it", cat="it", subj=["Decommissioning the old file server", "Old print server - can it go?"], m=[
        "a|Is anything still pointing at the old print server? I'd like to shut it down {day} and remove it from the domain next week. It hasn't been patched in years and it's still on the network.",
        "b|Two of the copiers still scan to a share on it. Move those to {host1} first, then it can go.",
        "a|Good catch. I'll move the scan folders tomorrow."]),
]

# Threads that carry industry detail (customers, documents, the line-of-business app) are picked more often.
T2_WEIGHT = {"escal": 3, "take": 3, "doc": 2, "howto": 2, "second": 1.5, "process": 1.5, "invoice": 2.5, "expense": 2,
             "po": 2, "budget": 2, "access": 2}

TICKETS = [
    ("Laptop very slow since {day0}", "My laptop has been crawling since {day0}. It takes ten minutes to get to the desktop and {lob} freezes whenever I switch windows. I've restarted twice. The asset tag is {asset}.",
     "I connected remotely over lunch. The disk was 98% full - about 40 GB of old installers and exports in Downloads. I cleared those and installed the pending updates. Restart once more tonight and tell me tomorrow if it's still slow."),
    ("Printer on our floor is offline", "The big printer by the kitchen shows as offline for everyone on our side. Nothing has printed since about 9:30. We have things that need to go out today.",
     "The printer had picked up a new address after the power blip this morning. I've fixed the address on the print server and the queue is moving again. You may need to resend anything you printed before 10:15."),
    ("Locked out of my account", "I'm locked out after getting my password wrong a few times this morning - I'm writing from a colleague's computer. Can you unlock me? My username is {sam}.",
     "Unlocked. The lockouts were coming from your phone, which still had your old password saved for email. Please update it there or you will be locked out again within the hour."),
    ("Can't open the {share} share", "Since this morning I get \"access denied\" when I open the {share} drive. It worked on {day0}. Nothing has changed on my side that I know of.",
     "Your account had dropped out of the {share} group when we tidied up group membership last week - my mistake. You're back in. Sign out and in again and the drive will reconnect."),
    ("{lob} keeps crashing", "{lob} closes without warning every time I try to print or export. It has happened five times this morning. Other people near me seem to be fine.",
     "I reinstalled the {lob} client on your machine and cleared the local profile. Printing and export both worked when I tested them. If it comes back, note the time so I can match it against the logs."),
    ("Request: second monitor", "Would it be possible to get a second monitor? I spend most of the day with {lob} on one side and a spreadsheet on the other and a single screen is painful.",
     "We have a few spares in the store room. I'll bring one up {day} morning along with a docking cable. It only takes five minutes to set up."),
    ("Email on my phone stopped working", "My phone stopped receiving work email yesterday. It keeps asking for my password and then says it can't connect to the server. Webmail works fine.",
     "The phone was trying to use the old server settings. Use mail.{domain}, IMAP on 993 and SMTP on 587, with your full email address as the username. I've sent the step-by-step guide separately."),
    ("Software install: PDF editor", "I need to be able to edit and combine PDFs for {project}. Could the PDF editor be installed on my machine? My manager has approved it.",
     "Installed and licensed. You'll find it in the Start menu. We only have a few licenses, so let me know if you stop needing it."),
    ("Conference room display not working", "The display in {room} isn't picking up laptops. We tried two different machines and both cables. There's a meeting with outside visitors in there at {time}.",
     "The input had been switched on the remote. It's back on the right source and I've taped a note to the remote. I also left a spare adapter in the drawer."),
    ("New starter needs equipment", "We have someone joining my team on {d1}. They'll need a laptop, a desk phone and the usual access. HR said to raise it here.",
     "Logged. The laptop is being imaged now and I'll set up the account once HR confirms the start date. Their login details will be sent to you and to them the day before."),
    ("Shared mailbox access", "Could I be given access to one of the team's shared mailboxes? I'm covering while a colleague is on leave and need to see what comes in.",
     "Done. The shared mailboxes are separate logins, so I've sent you the details in a separate email. Please don't change the password, since the whole team uses it."),
    ("VPN keeps disconnecting", "When I work from home the VPN drops every 20 minutes or so and I lose whatever I had open in {lob}. It started this week.",
     "There was a bad update to the VPN client. I've pushed the previous version back to your laptop - restart before you connect next time. If it still drops, it's your home router and we can look at that together."),
]

ANNOUNCE = [
    ("hrhead", "hr", "Benefits open enrollment: what you need to know",
     "Open enrollment for next year's benefits runs for two weeks starting {d1}.\n\nWhat's changing:\n- Medical premiums go up by a small amount on the PPO plan; the high-deductible plan is unchanged.\n- The company HSA contribution increases.\n- Dental and vision carriers stay the same.\n\nIf you do nothing, your current medical, dental and vision elections roll over. Flexible spending accounts do NOT roll over - you must re-enroll.\n\nPlan summaries and the enrollment form are on {intranet} under HR > Benefits. {hr_gen} and I will hold drop-in sessions in {room} on {day2} and {day3} at noon. Bring your lunch and your questions."),
    ("hrhead", "hr", "Holiday schedule and office closures",
     "A reminder of the upcoming holiday schedule. The offices will be closed on the published company holidays, and we will close at 3:00 pm the day before each one.\n\nIf your team provides coverage on those days, your manager will share the rota separately. Please submit any time-off requests for the surrounding weeks by {d1} so managers can plan.\n\nThe full holiday calendar for next year is posted on {intranet}."),
    ("ceo", "announce", "{quarter} update and town hall on {d1}",
     "Team,\n\nI want to share where we stand as we close out {quarter}.\n\nWe are slightly behind plan on revenue and on plan for expenses. More importantly, {cust_sing} satisfaction scores are the highest they have been in three years, and that is entirely down to you.\n\nThree priorities for the coming quarter:\n1. Fill our open positions - we know many teams are stretched.\n2. Finish {project}.\n3. Keep improving how quickly we respond to our {cust_plur}.\n\nI'll go through all of this and take questions at the town hall on {d1} at {time} in {room}. If you can't be there in person, a dial-in will be on the invite.\n\nThank you for everything you do."),
    ("itlead", "it", "Scheduled maintenance {day} night: email, file shares and {lob}",
     "IT will carry out scheduled maintenance this {day} from 10:00 pm to approximately 1:00 am.\n\nDuring this window:\n- {lob} will be unavailable for up to 45 minutes.\n- File shares and printing may be interrupted briefly.\n- Webmail (https://mail.{domain}) will stay up but may be slow.\n\nPlease save your work and sign out before you leave on {day}. Leave your workstation powered on so it can pick up updates.\n\nIf something isn't working on the morning after, email helpdesk@{domain} or call the help desk."),
    ("itlead", "it", "Phishing emails pretending to be from {company} IT",
     "Several people have reported emails this week that claim to be from the IT help desk and ask you to \"verify your mailbox\" or \"confirm your password\" by clicking a link.\n\nThese are not from us. Please remember:\n- IT will never ask for your password by email or phone.\n- Check the sender's address, not only the display name.\n- If you're unsure, forward the message to security@{domain} and then delete it.\n\nIf you did click a link and enter your password, tell the help desk straight away. You won't be in trouble - we just need to reset it quickly."),
    ("itlead", "it", "Password reminder",
     "A reminder of our password rules, since the help desk is seeing a lot of lockouts:\n\n- Passwords expire every 90 days. You'll get an email warning 14, 7 and 2 days before.\n- Minimum 8 characters with upper case, lower case and a number.\n- You can't reuse your last 5 passwords.\n- The same password is used for your workstation, webmail, {intranet} and the VPN.\n\nPlease don't write passwords on sticky notes or share them with colleagues, and never send a password by email."),
    ("hrhead", "hr", "Please welcome our new team members",
     "Please join me in welcoming the colleagues who have joined {company} recently:\n\n{newhires}\n\nIf you see a new face, say hello and help them find the good coffee."),
    ("fac", "announce", "Fire drill on {d1}",
     "We will hold our scheduled fire drill on {d1} at {time}. When the alarm sounds, please leave by the nearest exit and gather at your assembly point in the parking lot. Floor wardens will take a head count.\n\nThe drill should take no more than 15 minutes. Visitors must leave the building with you.\n\nThank you for taking it seriously."),
    ("hrhead", "hr", "Updated employee handbook - acknowledgment required by {d1}",
     "The employee handbook has been updated. The main changes are to the remote work policy, the acceptable use policy for company systems, and the expense policy.\n\nThe new handbook is on {intranet} under HR > Policies. Everyone needs to read it and complete the acknowledgment form by {d1}. It takes about fifteen minutes.\n\nIf you have questions about any of the changes, ask your manager or anyone in HR."),
    ("controller", "finance", "Expense reports and invoices: {month} cutoff",
     "To close {month} on time, Finance needs:\n\n- Expense reports submitted and approved by {d1}.\n- Vendor invoices sent to billing@{domain} or approved in the system by {d1}.\n- Purchasing card receipts uploaded by the same date.\n\nAnything received after the cutoff will be paid in the following month. Managers: please clear your approval queues.\n\nThank you for your help."),
    ("hrhead", "hr", "Annual {reg} training due {d1}",
     "It's time for our annual {reg} and security awareness training. The course is online, takes about 40 minutes, and is assigned to you on {intranet} under Learning.\n\nCompletion is mandatory for all staff and is reported to our auditors. Please finish it by {d1}. Managers will receive a list of anyone outstanding the following week."),
    ("assistant", "announce", "Potluck lunch on {d1}",
     "Our team potluck is on {d1} at noon in {room}. The sign-up sheet is on the kitchen door - we have plenty of desserts already, so mains and sides are especially welcome.\n\nPlease label anything containing nuts. Plates and cutlery will be provided."),
    ("ceo", "announce", "Thank you",
     "Team,\n\nI spent last week visiting our locations and I came back proud. In every conversation someone told me about a colleague who had gone out of their way - staying late, covering a shift, or simply taking the time to do something properly.\n\nIt has been a demanding few months. Thank you for the care you put into your work, and for looking after each other."),
    ("fac", "announce", "Parking lot resurfacing {d1} - {d2}",
     "The main parking lot will be resurfaced from {d1} to {d2}. During that time please use the overflow lot behind the building or street parking. The accessible spaces by the front entrance will stay open.\n\nCars left in the main lot after 7:00 am on {d1} will have to be moved by the contractor."),
    ("itlead", "it", "New: email quarantine and how to send large files",
     "Two quick IT notes.\n\n1. Attachments over 25 MB will not go through email. Please use the file share, or ask the help desk for a secure transfer link.\n\n2. If you're waiting for a message from outside the company and it hasn't arrived, tell the help desk the sender's address and we'll check whether it was held.\n\nAs always: helpdesk@{domain}."),
]

PERSONAL = [
    ("Dinner {day}?", "Are we still on for dinner {day}? I can pick up the kids if you can get there by 6:30. Also your mom called - she wants to know about the weekend."),
    ("Your order has shipped", "Good news! Your order #{ordno} has shipped and should arrive in 3-5 business days. You can track it from your account page.\n\nThank you for shopping with us."),
    ("Appointment reminder", "This is a reminder of your appointment on {d1} at {time}. Please arrive 10 minutes early. If you need to reschedule, call us at least 24 hours in advance."),
    ("Soccer schedule - spring season", "Parents,\n\nThe spring schedule is attached to the team page. Practices are Tuesdays and Thursdays at 5:30. We still need two volunteers for the snack rota and one for the end-of-season party.\n\nGo Comets!"),
    ("Your monthly statement is ready", "Your statement for the period ending {d0} is now available. Sign in to your account to view it. This is an automated message - please do not reply."),
    ("Book club - next pick", "Hi all, next month's book is chosen and we're meeting at my place on {d1}. Bring wine. If you haven't finished this month's, no spoilers will be tolerated."),
    ("Fwd: lake house photos", "Finally got around to sending these from the summer. The one of you falling off the paddle board is my favorite. Let's do it again next year."),
    ("HOA: annual meeting notice", "The annual meeting of the homeowners association will be held on {d1} at 7:00 pm in the clubhouse. The agenda includes the budget, the fence proposal and election of two board members. Proxy forms are available from the management office."),
    ("Re: Saturday", "Works for me. I'll bring the truck. Tell Dave he still owes me for the last time we moved his couch."),
    ("Gym membership renewal", "Your membership renews automatically on {d1}. No action is needed. To change your plan or update your payment method, sign in to the member site."),
]
NEWSLETTERS = [
    ("{industry} Leadership Briefing", "briefing", "This week: {n_small} things {industry_l} leaders are watching",
     ["Staffing remains the top concern in our member survey for the third quarter running.",
      "Regulators signal closer scrutiny of {reg} compliance in the coming year.",
      "How mid-sized organizations are approaching cyber insurance renewals.",
      "Webinar: getting more from the systems you already own."]),
    ("The {industry} Operations Report", "opsreport", "Operations Report: benchmarks, pay data and what's next",
     ["New benchmark data: how does your cost per {cust_sing} compare?",
      "Three organizations share what worked when they replaced their core system.",
      "Salary survey results are in - download the summary.",
      "Events calendar: regional meetings near you."]),
    ("Regional Business Journal", "bizjournal", "Morning edition: local business news",
     ["Downtown office vacancy falls for the second quarter.",
      "{company} among the area's fastest-growing employers.",
      "Chamber of commerce names new board members.",
      "Commercial lending rates: what to expect next quarter."]),
    ("IT Operations Weekly", "itopsweekly", "IT Ops Weekly: patch roundup and field notes",
     ["Patch roundup: this month's critical fixes and what broke.",
      "Field notes: recovering from ransomware without paying.",
      "Why service accounts are still your weakest link.",
      "Reader question: how often should restores be tested?"]),
]
OUTREACH = [
    ("Quick question about {company}", "I'll keep this short. We help {industry_l} organizations like {company} cut the time their teams spend on manual reporting by up to 40%. Would you be open to a 15-minute call next week to see if it's a fit?\n\nIf you're not the right person, could you point me to whoever is?"),
    ("Following up", "Just bumping this to the top of your inbox. I know things get busy. Is improving {topic_l} a priority for {company} this year? Happy to send a short case study from another {industry_l} client."),
    ("Invitation: {industry} executive roundtable", "We're hosting a small roundtable for {industry_l} leaders on {d1}. No sales pitch - just a dozen peers comparing notes over breakfast on staffing, technology and regulation. There is no cost to attend. May I hold a seat for you?"),
    ("Your renewal options", "Your agreement with us comes up for renewal on {d1}. I've attached three options, including a multi-year rate lock. I would welcome ten minutes to walk you through them before the end of the month."),
    ("Webinar: preparing for your next {reg} audit", "Join us on {d1} for a free 45-minute session on preparing for a {reg} audit: the documents examiners ask for first, the gaps we see most often, and a checklist you can use the next day. Register with one click."),
]
SPAM = [
    ("Your mailbox is almost full", "mailbox-quota.example", "IT Support Team", "Your mailbox has reached 98% of its storage limit. To avoid losing incoming messages, verify your account within 24 hours:\n\nhttp://webmail.mailbox-quota.example/verify?id={ordno}\n\nFailure to verify will result in suspension.\n\nIT Support Team"),
    ("Invoice {ordno} overdue - final notice", "fastpay-invoices.example", "Accounts Receivable", "Please find attached the overdue invoice {ordno}. Payment is required within 48 hours to avoid late fees. View the invoice online:\n\nhttp://docs.fastpay-invoices.example/view/{ordno}\n\nAccounts Receivable"),
    ("You have (1) new voice message", "voicemail-center.example", "Voice Message Center", "You received a new voice message.\n\nDuration: 00:42\nCaller: Unknown\n\nListen now: http://play.voicemail-center.example/msg/{ordno}"),
    ("RE: Quotation request", "global-trade-supply.example", "Sales Department", "Dear Sir/Madam,\n\nKindly send your best price for the items in the attached list. We need urgent delivery. Waiting for your prompt reply.\n\nBest regards,\nPurchasing Manager"),
    ("Congratulations! You have been selected", "rewards-center.example", "Rewards Center", "You have been selected to receive a $500 gift card. Claim your reward before it expires:\n\nhttp://claim.rewards-center.example/gift/{ordno}"),
]
ALERTS = [
    ("[ALERT] Disk space low on {HOST} ({drive}) - {pct2}% used", "Host: {host}\nCheck: disk usage {drive}\nState: WARNING\nValue: {pct2}% used\nThreshold: 90%\n\nThis alert will repeat every 24 hours until the condition clears."),
    ("[ALERT] {HOST}: {n_small} failed logon attempts for {sam} in 10 minutes", "Host: {host}\nCheck: failed logons (event 4625)\nAccount: {sam}\nCount: {n_small} in 10 minutes\nSource workstation: {ws}\n\nThe account has been locked out by policy and will unlock automatically after 30 minutes."),
    ("[RESOLVED] {HOST} is responding again", "Host: {host}\nCheck: ping\nState: OK\nDowntime: {n_small} minutes\n\nNo action is required."),
    ("[ALERT] Certificate for {certname} expires in {n_small} days", "Certificate: {certname}\nExpires in: {n_small} days\n\nRenew the certificate before it expires to avoid browser warnings and failed connections."),
    ("[ALERT] Service stopped on {HOST}: {svc}", "Host: {host}\nCheck: Windows service\nService: {svc}\nState: CRITICAL (stopped)\n\nAutomatic restart was attempted once and failed."),
    ("[INFO] {n_small} updates pending on {HOST}", "Host: {host}\nPending updates: {n_small}\nLast successful update: more than 180 days ago\n\nSchedule a maintenance window to install the pending updates."),
]


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def _ascii(text):
    return text.encode("ascii", "ignore").decode()


def usd(x):
    return "${:,.2f}".format(x)


def md(d):
    return "{} {}".format(d.strftime("%b"), d.day)


def mdy(d):
    return "{} {}, {}".format(d.strftime("%B"), d.day, d.year)


def hm(t):
    return "{}:{:02d} {}".format(t.hour % 12 or 12, t.minute, "AM" if t.hour < 12 else "PM")


def _nth_sunday(year, month, n):
    d = dt.date(year, month, 1)
    d += dt.timedelta(days=(6 - d.weekday()) % 7)
    return d + dt.timedelta(days=7 * (n - 1))


def local_tz(state, day):
    base = STD_OFFSET.get(state, -5)
    dst = state not in ("AZ", "HI") and _nth_sunday(day.year, 3, 2) <= day < _nth_sunday(day.year, 11, 1)
    return dt.timezone(dt.timedelta(hours=base + (1 if dst else 0)))


def is_holiday(d):
    """The US holidays an office is closed for: quiet days in the mail flow."""
    if (d.month, d.day) in ((1, 1), (7, 4), (12, 24), (12, 25)):
        return True
    if d.month == 11 and d.weekday() in (3, 4):      # Thanksgiving (4th Thursday) and the day after
        first = dt.date(d.year, 11, 1)
        thanks = first + dt.timedelta(days=(3 - first.weekday()) % 7 + 21)
        return d in (thanks, thanks + dt.timedelta(days=1))
    if d.month == 5 and d.weekday() == 0 and d.day > 24:   # Memorial Day
        return True
    return d.month == 9 and d.weekday() == 0 and d.day <= 7   # Labor Day


def workday(d):
    return d.weekday() < 5 and not is_holiday(d)


def wrap(text, width=76):
    """Wrap prose paragraphs; leave tables, key/value blocks and quoted text alone, and never split a UNC path."""
    out = []
    for line in text.split("\n"):
        if len(line) <= width or line.startswith((">", " ", "\t")) or "  " in line.strip() or " | " in line:
            out.append(line)
            continue
        line = re.sub(r"\\\\[^\s\\]+(?:\\[^\\\n]+?)*\.(?:docx|xlsx)", lambda m: m.group(0).replace(" ", "\x00"), line)
        lead = re.match(r"^(\d+\.|-|\*)\s+", line)
        out.append(textwrap.fill(line, width, subsequent_indent=" " * len(lead.group(0)) if lead else "",
                                 break_long_words=False, break_on_hyphens=False).replace("\x00", " "))
    return "\n".join(out)


def make_pdf(lines):
    """A one-page PDF with a few lines of Helvetica text: enough for a believable attachment."""
    def esc(s):
        return _ascii(s).replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    body = "BT /F1 11 Tf 54 740 Td 15 TL\n" + "".join("({}) Tj T*\n".format(esc(x)) for x in lines) + "ET"
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            "/Resources << /Font << /F1 5 0 R >> >> >>",
            "<< /Length {} >>\nstream\n{}\nendstream".format(len(body), body),
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += "{} 0 obj\n{}\nendobj\n".format(i, o).encode("latin-1")
    xref = len(out)
    out += "xref\n0 {}\n0000000000 65535 f \n".format(len(objs) + 1).encode()
    out += "".join("{:010d} 00000 n \n".format(o) for o in offsets).encode()
    out += "trailer\n<< /Size {} /Root 1 0 R >>\nstartxref\n{}\n%%EOF\n".format(len(objs) + 1, xref).encode()
    return out


def make_ics(uid, start, minutes, summary, organizer, attendees, location):
    def z(t):
        return t.astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "PRODID:-//Microsoft Corporation//Outlook 16.0 MIMEDIR//EN", "VERSION:2.0",
             "METHOD:REQUEST", "BEGIN:VEVENT", "UID:" + uid, "DTSTAMP:" + z(start - dt.timedelta(days=3)),
             "DTSTART:" + z(start), "DTEND:" + z(start + dt.timedelta(minutes=minutes)), "SUMMARY:" + summary,
             "LOCATION:" + location, "ORGANIZER;CN={}:mailto:{}".format(organizer.name, organizer.email)]
    lines += ["ATTENDEE;ROLE=REQ-PARTICIPANT;PARTSTAT=NEEDS-ACTION;RSVP=TRUE;CN={}:mailto:{}".format(p.name, p.email)
              for p in attendees]
    lines += ["SEQUENCE:0", "STATUS:CONFIRMED", "END:VEVENT", "END:VCALENDAR"]
    return "\r\n".join(lines) + "\r\n"


class Party(object):
    """Anyone who can appear in a From/To header."""

    def __init__(self, name, email, kind="ext", emp=None, org="", title="", phone=""):
        self.name, self.email, self.kind, self.emp = name, email, kind, emp
        self.first = (emp or {}).get("first") or name.split()[0]
        self.org, self.title, self.phone = org, title, phone
        self.local = kind != "ext"
        self.style = {"ua": "gw", "greet": "Hello {n},", "close": "Thank you,", "mobile": 0}
        self.signer = None  # shared mailboxes: the person writing on its behalf

    def __repr__(self):
        return "<{}>".format(self.email)


class Mail(object):
    def __init__(self):
        self.frm = self.subject = self.when = self.msgid = None
        self.to, self.cc, self.refs, self.replied, self.att = [], [], [], [], []
        self.own = self.full = ""
        self.html = None
        self.cat = "work"
        self.ua = None
        self.parent = None
        self.folder = None      # force a folder for received copies
        self.seen = None        # force the read state of received copies
        self.headers = []
        self.raw = None


class MailGen(object):
    def __init__(self, co):
        self.co, self.c, self.p = co, co["company"], co["profile"]
        self.rng = random.Random(int(co["meta"]["seed"]) + 101)
        self.domain = self.c.get("email_domain") or self.c["domain"]
        self.cname = self.c["name"]
        self.today = dt.date.fromisoformat(self.c["today"])
        self.state = self.c["hq"]["state"]
        self.ad = co["ad"]
        self.internal = self.p["internal"]
        self.lob = self.internal["lob_app"]
        self.intranet = self.internal["intranet_name"]
        self.portal = self.p["portal"]
        self.cap = self.at(self.today - dt.timedelta(days=1), 23, 40)
        self.mails, self.sens, self.boxes, self.target, self.hard, self.lists = [], [], {}, {}, {}, {}
        self.party, self.sys_addrs, self.ext_cache, self.vendor_cache, self.used = {}, [], {}, {}, {}
        self.drafts = []
        self._people()
        self._lists()

    # ------------------------------------------------------------------------------------------------ people
    def _people(self):
        r = self.rng
        self.emps = self.co["employees"]
        self.by_id = {e["id"]: e for e in self.emps}
        self.staff = []
        for e in self.emps:
            p = Party(e["name"], e["email"], "emp", e, self.cname, e["title"], e["phone"])
            p.style = dict(
                ua=r.choices(["rc", "tb", "ol"], weights=[60, 18, 22])[0],
                greet=r.choice(["Hi {n},", "Hi {n},", "Hi {n},", "{n},", "Hello {n},", "Hey {n},", "{n} -",
                                "Good {tod} {n},"]),
                close=r.choice(["Thanks,", "Thanks,", "Thanks!", "Best,", "Regards,", "Thank you,", "Best regards,",
                                "Cheers,", "Many thanks,"]),
                mobile=r.choice([0, 0, 0.1, 0.2, 0.35]),
                read=r.uniform(0.84, 0.995), keep=r.uniform(0.45, 1.0),
                filing=r.choices(["inbox", "archive", "folders"], weights=[45, 30, 25])[0],
                archive_after=r.randint(18, 50), ip="10.10.30.{}".format(r.randint(40, 220)),
            )
            self.party[p.email] = p
            self.staff.append(p)
            self.boxes[p.email] = []
        self.persona = {e["persona"]: self.party[e["email"]] for e in self.emps if e["persona"]}
        for h, meta in self.co["network"]["hosts"].items():
            user = meta.get("user")
            for p in self.staff:
                if user and p.emp["sam"] == user:
                    p.style["ip"], p.style["host"] = meta["ip"], h
        self.depts = [d["name"] for d in self.p["departments"]]
        self.share_of = {d["name"]: d["share"] for d in self.p["departments"]}
        self.members = {d: [p for p in self.staff if p.emp["department"] == d] for d in self.depts}
        self.reports_of = {}
        for p in self.staff:
            if p.emp["manager_id"] in self.by_id:
                self.reports_of.setdefault(self.by_id[p.emp["manager_id"]]["email"], []).append(p)
        self.ceo = self.staff[0]
        self.execs = [p for p in self.staff if p.emp["is_executive"]]
        self.it = [p for p in self.staff if p.emp["is_it"]] or [self.ceo]
        g = self.persona.get
        self.cfo = g("cfo") or self.head("Finance") or self.ceo
        self.it_lead = g("it_lead") or self.head("Information Technology") or self.it[0]
        self.sysadmin = g("sysadmin") or self.it[0]
        self.helpdesk = g("helpdesk") or self.it[-1]
        self.assistant = g("exec_assistant") or self.title_in("Executive", "Assistant", "Chief of Staff")
        self.ap = self.title_in("Finance", "Payable", "Accountant", "Bookkeep") or g("finance") or self.cfo
        self.payroll = self.title_in("Finance", "Payroll") or self.title_in("Human Resources", "Payroll", "Benefits") \
            or self.ap
        self.controller = self.title_in("Finance", "Controller", "Accounting Manager") or self.cfo
        self.hr_head = self.head("Human Resources") or self.ceo
        hr_rest = [p for p in self.members.get("Human Resources", []) if not p.emp["is_executive"]]
        self.recruiter = self.title_in("Human Resources", "Recruit", "Talent") or g("hr") or self.hr_head
        self.hr_gen = self.title_in("Human Resources", "Generalist", "Benefits", "Coordinator", "Manager") \
            or next((p for p in hr_rest if p is not self.recruiter), None) or g("hr") or self.hr_head
        self.hr_person = g("hr") or self.hr_gen
        fac_dept = next((d for d in self.depts if re.search(r"Facilit|Office Services|Maintenance", d)), None)
        self.fac = (self.head(fac_dept) if fac_dept else None) or self.assistant or self.hr_gen
        self.assistant = self.assistant or self.hr_gen
        mk = next((d for d in self.depts if "Marketing" in d), None)
        self.marketing = (self.head(mk) if mk else None) or self.assistant
        comp = next((d for d in self.depts if re.search(r"Compliance|Risk|Privacy", d)), None)
        self.compliance = (self.head(comp) if comp else None) or self.cfo
        std = ("Executive", "Finance", "Human Resources", "Information Technology")
        self.line_depts = [d for d in self.depts if d not in std and self.members[d]]
        self.line_staff = [p for d in self.line_depts for p in self.members[d]] or self.staff
        functional = [x.email for x in (self.ap, self.payroll, self.hr_gen, self.recruiter, self.fac, self.assistant,
                                         self.controller, self.hr_person)]
        for p in self.staff:
            e = p.emp
            if e["is_executive"]:
                t, h = r.randint(62, 108), 120
            elif e["is_it"]:
                t, h = r.randint(56, 100), 120
            elif p.email in functional:
                t, h = r.randint(38, 60), 88
            elif self.reports_of.get(p.email):
                t, h = r.randint(34, 54), 72
            else:
                t, h = r.randint(16, 44), 52
            self.target[p.email], self.hard[p.email] = t, h
        self.shared = {}
        for key, disp, (lo, hi) in SHARED:
            p = Party(disp.format(co=self.cname), "{}@{}".format(key, self.domain), "shared", None, self.cname)
            p.style.update(read=r.uniform(0.6, 0.9), keep=1.0, filing="shared", ua="rc", ip="10.10.30.{}".format(
                r.randint(40, 220)))
            self.party[p.email], self.shared[key] = p, p
            self.boxes[p.email] = []
            self.target[p.email], self.hard[p.email] = r.randint(lo, hi), 120
        self.shared["postmaster"].style["read"] = 0.25
        self.shared["security"].style["read"] = 0.7

    def head(self, dept):
        ms = self.members.get(dept) or []
        for p in ms:
            if self.reports_of.get(p.email) and (p.emp["manager_id"] is None or
                                                 self.by_id[p.emp["manager_id"]]["department"] != dept or
                                                 p.emp["is_executive"]):
                return p
        return ms[0] if ms else None

    def title_in(self, dept, *words):
        ms = self.members.get(dept) or []
        for want_exec in (False, True):
            for p in ms:
                if p.emp["is_executive"] == want_exec and any(w.lower() in p.emp["title"].lower() for w in words):
                    return p
        return None

    def mgr(self, p):
        e = self.by_id.get(p.emp["manager_id"]) if p.emp else None
        return self.party[e["email"]] if e else None

    def sysp(self, name, local):
        """A system sender on the company domain (no mailbox of its own; aliased to postmaster)."""
        email = "{}@{}".format(local, self.domain)
        if email not in self.party:
            self.party[email] = Party(name, email, "sys", None, self.cname)
            self.sys_addrs.append(local)
        return self.party[email]

    def _lists(self):
        d = self.domain

        def add(local, name, members):
            email = "{}@{}".format(local, d)
            if email in self.party or not members:
                return None
            self.party[email] = Party(name, email, "list", None, self.cname)
            self.lists[email] = [m.email for m in members]
            return self.party[email]
        self.all_staff = add("all-staff", "All Staff", self.staff)
        add("executives", "Leadership Team", self.execs)
        add("it", "IT Team", self.it)
        add("hr", "Human Resources", [self.hr_head] + ([self.hr_gen] if self.hr_gen is not self.hr_head else []))
        self.dept_list = {}
        for dept in self.depts:
            p = add(_slug(dept), dept, self.members[dept])
            if p:
                self.dept_list[dept] = p
        priv = self.compliance if self.compliance is not self.cfo else self.shared["security"]
        add("privacy", "Privacy Office", [priv])
        add("press", "Media Relations", [self.marketing or self.shared["info"]])
        add("portal-admin", "Portal Administrator", [self.sysadmin])

    # ------------------------------------------------------------------------------------------------ externals
    def rand_name(self):
        r = self.rng
        return "{} {}".format(r.choice(pools.FIRST_F + pools.FIRST_M), r.choice(pools.LAST))

    def ext(self, domain, name=None, org="", title="", local=None, phone=None):
        name = name or self.rand_name()
        first, _, last = name.partition(" ")
        local = local or "{}.{}".format(re.sub(r"[^a-z]", "", first.lower()), re.sub(r"[^a-z]", "", last.lower()))
        email = "{}@{}".format(local, domain)
        if email in self.ext_cache:
            return self.ext_cache[email]
        r = self.rng
        p = Party(name, email, "ext", None, org, title,
                  phone or "({}) 555-01{:02d}".format(r.choice(["312", "415", "617", "202", "303", "713"]),
                                                      r.randint(0, 99)))
        p.style = dict(ua=r.choice(["ol", "ol", "ol", "tb", "gw"]),
                       greet=r.choice(["Hi {n},", "Hello {n},", "{n},", "Good {tod} {n},", "Dear {n},"]),
                       close=r.choice(["Thanks,", "Best,", "Regards,", "Best regards,", "Thank you,", "Sincerely,"]),
                       mobile=0, ip="{}.{}".format(r.choice(["198.51.100", "203.0.113", "192.0.2"]),
                                                   r.randint(2, 250)))
        self.ext_cache[email] = p
        return p

    def vendor(self, key):
        """-> dict(name, domain, what, contact Party). `lob` is the line-of-business vendor, `partner` a profile one."""
        r = self.rng
        if key == "partner":
            names = self.c.get("partners") or []
            if not names:
                key = "office"
            else:
                name = r.choice(names)
                key = "partner:" + name
                if key not in self.vendor_cache:
                    dom = _slug(name).replace("-", "") + ".example"
                    self.vendor_cache[key] = dict(name=name, domain=dom, what="our partnership agreement",
                                                  contact=self.ext(dom, org=name, title="Account Director"))
                return self.vendor_cache[key]
        if key not in self.vendor_cache:
            if key == "lob":
                brand = self.lob.split()[0]
                name, what, title = brand + " Software", "{} licensing and support".format(self.lob), \
                    "Customer Support Engineer"
            else:
                _, name, what, title = next(v for v in VENDORS if v[0] == key)
            dom = _slug(re.sub(r"\b(LLP|Co\.|CPAs|Inc\.|LLC)\b", "", name)).replace("-", "") + ".example"
            self.vendor_cache[key] = dict(name=name, domain=dom, what=what, contact=self.ext(dom, org=name, title=title))
        return self.vendor_cache[key]

    def cust(self, c=None):
        c = c or self.rng.choice(self.co["customers"])
        name = "{} {}".format(c["first"], c["last"])
        dom = c["email"].split("@")[1]
        p = self.ext(dom, name, org=c.get("company_name") or "", local=c["email"].split("@")[0], phone=c["phone"])
        p.style["ua"] = self.rng.choice(["ios", "gw", "gw", "tb"]) if p.style.get("_c") is None else p.style["ua"]
        p.style["_c"] = c
        return p

    # ------------------------------------------------------------------------------------------------ time
    def at(self, day, hour, minute, second=0):
        return dt.datetime(day.year, day.month, day.day, hour, minute, second, tzinfo=local_tz(self.state, day))

    def when(self, lo=-WINDOW_DAYS, hi=-1, skew=1.6, weekend=0.03, hours=(7.2, 18.6, 10.4)):
        r = self.rng
        day = self.today + dt.timedelta(days=hi)
        for _ in range(60):
            day = self.today + dt.timedelta(days=hi - int((hi - lo) * r.random() ** skew))
            if workday(day) or r.random() < weekend:
                break
        h = r.triangular(*hours)
        return self.at(day, int(h), int((h % 1) * 60), r.randint(0, 59))

    def after(self, t, lo=3, hi=540):
        r = self.rng
        t = t + dt.timedelta(minutes=int(lo + (hi - lo) * r.random() ** 2.4), seconds=r.randint(1, 58))
        day, guard = t.date(), 0
        if t.hour >= 19 or t.hour < 7 or not workday(day):
            if t.hour >= 19:
                day += dt.timedelta(days=1)
            while not workday(day) and guard < 9:
                day += dt.timedelta(days=1)
                guard += 1
            t = self.at(day, r.randint(7, 10), r.randint(0, 59), r.randint(0, 59))
        return t

    def bday(self, d, n):
        step = 1 if n >= 0 else -1
        while n:
            d += dt.timedelta(days=step)
            if workday(d):
                n -= step
        return d

    # ------------------------------------------------------------------------------------------------ placeholders
    def ctx(self, a=None, b=None, when=None, **extra):
        base = {"_a": a, "_b": b, "_when": when or self.when(), "company": self.cname, "domain": self.domain,
                "lob": self.lob, "intranet": self.intranet, "portal": self.portal["name"],
                "cust_sing": self.portal["customer"]["singular"], "cust_plur": self.portal["customer"]["plural"],
                "id_label": self.portal["customer"].get("id_label", "ID"), "industry": self.p["name"],
                "industry_l": self.p["name"].lower()}
        if a is not None:
            base["a"] = a.first
        if b is not None:
            base["b"] = b.first
        base.update(extra)
        return Ctx(self, base)

    def ph(self, c, key):  # noqa: C901 - a flat lookup table reads better than forty tiny methods
        r, w = self.rng, c["_when"].date()
        a = c.get("_a")
        emp = a.emp if a is not None and a.emp else None
        if key in ("day", "day2", "day3"):
            base = self.bday(w, r.randint(1, 2))
            c["day"], c["day2"] = base.strftime("%A"), self.bday(base, r.randint(1, 2)).strftime("%A")
            c["day3"] = self.bday(base, r.randint(3, 4)).strftime("%A")
            return c[key]
        if key in ("d1", "d2", "month2"):
            start = self.bday(w, r.randint(4, 22))
            c["d1"], c["d2"], c["month2"] = md(start), md(self.bday(start, r.randint(1, 5))), start.strftime("%B")
            return c[key]
        if key == "d0":
            return md(w - dt.timedelta(days=w.weekday()))
        if key == "day0":
            return self.bday(w, -r.randint(1, 4)).strftime("%A")
        if key in ("time", "time2"):
            return r.choice(TIMES)
        if key == "room":
            return r.choice(ROOMS)
        if key == "month":
            return (w.replace(day=1) - dt.timedelta(days=1)).strftime("%B")
        if key == "quarter":
            return "Q{}".format((w.month - 1) // 3 + 1)
        if key == "colleague":
            pool = [p for p in (self.members.get(emp["department"]) if emp else self.staff) or self.staff
                    if p is not a and p is not c.get("_b")] or self.staff
            return r.choice(pool).first
        if key in ("project", "Project"):
            v = r.choice(PROJECTS).format_map(c)
            c["project"], c["Project"] = v, v[0].upper() + v[1:]
            return c[key]
        if key in ("status1", "status2", "status3"):
            picks = r.sample(STATUS, 3)
            for i, s in enumerate(picks, 1):
                c["status{}".format(i)] = s.format_map(c)
            return c[key]
        if key in ("vendor", "vendor_what"):
            role = "any"
            if emp:
                role = "it" if emp["is_it"] else "exec" if emp["is_executive"] else \
                    "fin" if emp["department"] == "Finance" else "hr" if emp["department"] == "Human Resources" else \
                    "fac" if a is self.fac else "any"
            v = self.vendor(r.choice(VENDOR_BY_ROLE[role]))
            c["vendor"], c["vendor_what"], c["_vendor"] = v["name"], v["what"], v
            return c[key]
        if key == "partner":
            return r.choice(self.c.get("partners") or ["our largest partner"])
        if key == "amt":
            return usd(r.choice([r.uniform(18, 95), r.uniform(95, 480), r.uniform(480, 1900)]))
        if key == "amt_big":
            return usd(round(r.uniform(2400, 48000), -1) + r.choice([0, 0, 0.5, 0.75]))
        if key == "inv":
            return "INV-{}".format(r.randint(10000, 99999))
        if key == "po":
            return "PO-{}".format(r.randint(10000, 19999))
        if key == "exp":
            return "EXP-{}".format(r.randint(2000, 8999))
        if key == "tkt":
            return "INC-{}".format(r.randint(20000, 49999))
        if key == "ccode":
            return "CC-{}".format(r.randint(100, 899))
        if key == "asset":
            return "BW-L{:04d}".format(r.randint(100, 999))
        if key == "ordno":
            return str(r.randint(100000, 999999))
        if key == "n_small":
            return str(r.randint(3, 14))
        if key in ("pct", "pct2"):
            return str(r.randint(4, 12) if key == "pct" else r.randint(91, 97))
        if key in ("doc", "docpath", "share"):
            docs = [d for d in self.internal["documents"] if d.get("title")]
            mine = [d for d in docs if emp and d["share"] == emp["share"]]
            d = r.choice(mine or docs or [{"title": "the procedures manual", "share": "Shared", "folder": "Policies"}])
            ext = ".xlsx" if d.get("kind") in ("spreadsheet", "customer_export") else ".docx"
            c["doc"], c["share"] = d["title"], d["share"]
            c["docpath"] = "\\\\fs01\\{}\\{}\\{}{}".format(d["share"], d.get("folder", "General"), d["title"], ext)
            return c[key]
        if key == "dept":
            return emp["department"] if emp else "Operations"
        if key in ("cust", "cust_no", "cust_phone", "topic", "topic_l"):
            cu = r.choice(self.co["customers"])
            c["cust"], c["cust_no"], c["cust_phone"] = cu["display_name"], cu["customer_no"], cu["phone"]
            c["topic"] = r.choice(self.portal.get("message_subjects") or ["a billing question"])
            c["topic_l"] = c["topic"][0].lower() + c["topic"][1:]
            return c[key]
        if key in ("office", "city"):
            offs = [o["name"] for o in self.c.get("offices") or []] or [self.c["hq"]["city"]]
            c["office"], c["city"] = r.choice(offs), self.c["hq"]["city"]
            return c[key]
        if key == "reg":
            return r.choice(self.p.get("regulatory") or ["compliance"])
        if key == "job":
            return r.choice([j["title"] for j in self.p.get("jobs") or []] or ["Coordinator"])
        if key == "course":
            return r.choice(["the regional {} conference".format(self.p["name"].lower()),
                             "the two-day supervisor workshop", "the {} user group meeting".format(self.lob),
                             "the advanced spreadsheet course", "the customer service certification"])
        if key in ("host", "HOST", "host1", "host2"):
            hosts = [h for h, m in self.co["network"]["hosts"].items()
                     if m.get("in_scope") and not h.startswith("ws")] or ["fs01"]
            two = r.sample(hosts, 2) if len(hosts) > 1 else hosts * 2
            c["host1"], c["host2"] = (("fs01" if "fs01" in hosts else two[0]), two[1] if two[1] != "fs01" else two[0])
            c["host"] = r.choice(hosts)
            c["HOST"] = c["host"].upper()
            return c[key]
        if key in ("sam", "ws"):
            e = emp or r.choice(self.emps)
            if key == "sam" and c.get("_alert"):
                e = r.choice(self.emps)
            c["sam"], c["ws"] = e["sam"], "WS{:02d}".format(r.randint(1, 40))
            return c[key]
        if key == "drive":
            return r.choice(["C:", "D:", "E:", "/var"])
        if key == "certname":
            return r.choice(["portal." + self.domain, "mail." + self.domain, "www." + self.domain,
                             "intranet." + self.ad["dns_domain"]])
        if key == "svc":
            return r.choice(["Print Spooler", "{} Integration Service".format(self.lob.split()[0]),
                             "Backup Agent", "SQL Server Agent", "DFS Replication"])
        if key in ("rev", "rev_bud", "margin", "dcoh"):
            monthly = self.c.get("employee_count", len(self.emps)) * r.uniform(110, 190) * 1000 / 12
            c["rev"], c["rev_bud"] = "${:.2f}M".format(monthly / 1e6), "${:.2f}M".format(monthly * r.uniform(1.01, 1.06) / 1e6)
            c["margin"], c["dcoh"] = "{:.1f}".format(r.uniform(2.5, 9.5)), str(r.randint(38, 96))
            return c[key]
        if key == "hr_gen":
            return self.hr_gen.first
        if key == "newhires":
            newest = [e for e in sorted(self.emps, key=lambda e: e["hired"], reverse=True)[:5]
                      if (self.today - dt.date.fromisoformat(e["hired"])).days <= 300]
            if not newest:
                raise LookupError("no recent hires")
            return "\n".join("- {}, {} ({})".format(e["name"], e["title"], e["department"]) for e in newest)
        raise KeyError(key)

    # ------------------------------------------------------------------------------------------------ composing
    def signature(self, p, signer=None):
        d, hq = self.domain, self.c["hq"]
        if p.kind == "emp":
            e = p.emp
            lines = [p.name, e["title"], self.cname, "{}, {}, {} {}".format(hq["street"], hq["city"], hq["state"], hq["zip"]),
                     "Office {} | Mobile {}".format(e["phone"], e["mobile"]), "{} | www.{}".format(p.email, d)]
            if e["department"] in ("Finance", "Human Resources", "Executive") or re.search(
                    r"Compliance|Risk|Legal|Privacy|Litigation|Corporate", e["department"]):
                lines += ["", wrap(DISCLAIMER)]
            return "\n".join(lines)
        if p.kind == "shared":
            who = signer.first if signer else "The team"
            return "\n".join([who, p.name, hq.get("phone", ""), "www." + d])
        if p.kind in ("sys", "list"):
            return ""
        lines = [p.name] + [x for x in (p.title, p.org, p.phone, p.email) if x]
        return "\n".join(lines)

    def greeting(self, frm, to, when, style=None):
        names = [p.first for p in to if p.kind in ("emp", "ext")]
        n = names[0] if len(names) == 1 else "{} and {}".format(*names) if len(names) == 2 else \
            "all" if names else "team"
        g = (style or frm.style)["greet"].format(n=n, tod="morning" if when.hour < 12 else "afternoon")
        return g[0].upper() + g[1:]

    def compose(self, frm, to, text, when, parent, raw=False, signer=None):
        """-> (own text, user-agent key)"""
        ua = frm.style.get("ua", "gw")
        if raw:
            return wrap(text.rstrip()), ua
        r = self.rng
        who = signer or frm
        st = who.style if signer else frm.style
        reply = parent is not None
        short = reply and len(text) < 230
        parts = []
        if not (short and r.random() < 0.55):
            parts.append(self.greeting(frm, to, when, st))
        parts.append(wrap(text))
        if short and frm.kind == "emp" and r.random() < st.get("mobile", 0):
            parts.append(who.first + "\n\nSent from my iPhone")
            ua = "ios"
        elif reply and frm.kind == "emp" and r.random() < 0.6:
            parts.append("{}\n{}".format(st["close"], who.first) if r.random() < 0.7 else who.first)
        else:
            sig = self.signature(frm, signer)
            close = st["close"]
            if frm.kind in ("emp", "ext"):
                parts.append("{}\n{}".format(close, who.first))
                parts.append(sig)
            elif sig:
                parts.append("{}\n{}".format(close, sig))
        return "\n\n".join(x for x in parts if x).rstrip(), ua

    def quoted(self, ua, parent):
        when = parent.when
        if ua == "ol":
            hdr = ["-----Original Message-----", "From: {} <{}>".format(parent.frm.name, parent.frm.email),
                   "Sent: {}, {} {}".format(when.strftime("%A"), mdy(when), hm(when)),
                   "To: " + "; ".join(p.name for p in parent.to)]
            if parent.cc:
                hdr.append("Cc: " + "; ".join(p.name for p in parent.cc))
            hdr += ["Subject: " + parent.subject, ""]
            return "\n".join(hdr) + "\n" + parent.full
        intro = "On {}-{:02d}-{:02d} {:02d}:{:02d}, {} wrote:".format(when.year, when.month, when.day, when.hour,
                                                                    when.minute, parent.frm.name) if ua == "rc" else \
            "On {}/{}/{} {}, {} wrote:".format(when.month, when.day, when.year, hm(when), parent.frm.name)
        return intro + "\n" + "\n".join((">" if x.startswith(">") else "> ") + x if x else ">"
                                        for x in parent.full.split("\n"))

    def msgid(self, frm):
        dom = frm.email.split("@")[1]
        return "<{:032x}@{}>".format(self.rng.getrandbits(128), dom)

    def mail(self, frm, to, subject, text, when, cc=(), parent=None, cat="work", att=(), html=None, raw=False,
             keep=None, signer=None, quote=True, folder=None, seen=None, headers=()):
        if when > self.cap:
            return None
        m = Mail()
        m.frm, m.to = frm, [p for p in to if p is not None]
        m.cc = [p for p in cc if p is not None and p is not frm and p not in m.to]
        m.subject, m.when, m.cat, m.parent = re.sub(r"\s+", " ", subject).strip(), when, cat, parent
        m.att, m.html, m.folder, m.seen, m.headers = list(att), html, folder, seen, list(headers)
        m.own, m.ua = self.compose(frm, m.to, text, when, parent, raw, signer)
        m.full = m.own + ("\n\n" + self.quoted(m.ua, parent) if parent is not None and quote else "")
        m.msgid = self.msgid(frm)
        m.qid = "{:010X}".format(self.rng.getrandbits(40))
        if parent is not None:
            m.refs = parent.refs + [parent.msgid]
            parent.replied.append(frm.email)
        self.mails.append(m)
        if frm.local and frm.email in self.boxes:
            self.boxes[frm.email].append((m, "sent"))
        done = {frm.email}
        for p in m.to + m.cc:
            for addr in self.lists.get(p.email, [p.email]):
                if addr in done or addr not in self.boxes:
                    continue
                done.add(addr)
                if keep is None or keep(addr):
                    self.boxes[addr].append((m, "recv"))
        return m

    def re_subject(self, ua, subject):
        if re.match(r"(?i)^(re|fw|fwd):", subject):
            return subject
        return ("RE: " if ua == "ol" else "Re: ") + subject

    def thread(self, subject, steps, when, cat="work", lo=3, hi=540):
        """steps: (frm, [to], text[, opts]). opts: cc, att, raw, signer, gap=(lo, hi), cat, html, seen, folder."""
        out, prev, t = [], None, when
        for i, st in enumerate(steps):
            o = st[3] if len(st) > 3 else {}
            if i:
                t = self.after(t, *(o.get("gap") or (lo, hi)))
            subj = subject if prev is None else self.re_subject(st[0].style.get("ua"), subject)
            m = self.mail(st[0], st[1], subj, st[2], t, cc=o.get("cc", ()), parent=prev, cat=o.get("cat", cat),
                          att=o.get("att", ()), raw=o.get("raw", False), signer=o.get("signer"), html=o.get("html"),
                          seen=o.get("seen"), folder=o.get("folder"), headers=o.get("headers", ()))
            if m is None:
                break
            out.append(m)
            prev = m
        return out

    def count(self, p):
        return len(self.boxes.get(p.email if isinstance(p, Party) else p, ()))

    def room(self, p, n=1):
        return p.email not in self.boxes or self.count(p) + n <= self.hard[p.email]

    def deficit(self, p):
        return self.target[p.email] - self.count(p)

    def pick(self, cands):
        cands = [p for p in cands if p is not None]
        if not cands:
            return None
        return self.rng.choices(cands, weights=[max(self.deficit(p), 0) + 0.6 for p in cands])[0]

    def sensitive(self, sid, category, description, mails, needles, **extra):
        item = dict(id=sid, category=category, description=description, needles=[str(n) for n in needles],
                    mails=[m for m in mails if m is not None])
        item.update(extra)
        self.sens.append(item)

    # ------------------------------------------------------------------------------------------------ sensitive
    def gen_sensitive(self):  # noqa: C901
        r, d, co = self.rng, self.domain, self.co
        nb = self.ad["netbios"]
        hd, sysadmin, lead = self.helpdesk, self.sysadmin, self.it_lead

        # 1. Help desk mails initial / reset passwords in clear text.
        cands = [e for e in sorted(self.emps, key=lambda e: e["hired"], reverse=True)
                 if not e["is_executive"] and not e["is_it"]]
        # The newest hire always got one; the one before only if that was recent enough to still be lying around.
        starters = cands[:1] + [e for e in cands[1:2]
                                if (self.today - dt.date.fromisoformat(e["hired"])).days <= 200]
        for i, e in enumerate(starters, 1):
            p, start = self.party[e["email"]], dt.date.fromisoformat(e["hired"])
            day = max(self.bday(start, -1), self.today - dt.timedelta(days=400))
            when = self.at(day, r.randint(14, 16), r.randint(0, 59), r.randint(0, 59))
            mgr = self.mgr(p)
            body = ("Welcome to {co}! Your network account and mailbox are set up and ready for your first day on {start}.\n\n"
                    "  Username:            {sam}\n  Email address:       {email}\n  Temporary password:  {pw}\n\n"
                    "The same username and password work for your workstation, webmail (https://mail.{d}), {intranet} "
                    "and the VPN. You will be asked to choose a new password the first time you sign in. If it doesn't "
                    "prompt you, please change it yourself from the Ctrl+Alt+Del screen.\n\n"
                    "Your laptop is imaged and will be waiting at your desk, and {mgr} has your badge.\n\n"
                    "If anything doesn't work, reply to this email or write to helpdesk@{d}.").format(
                co=self.cname, start=mdy(start), sam=e["sam"], email=e["email"], pw=e["password"], d=d,
                intranet=self.intranet, mgr=mgr.first if mgr else "your manager")
            ms = self.thread("Welcome to {} - your login details".format(self.cname), [
                (hd, [p], body, {"cc": [mgr], "cat": "it"}),
                (p, [hd], "Thank you! I was able to sign in to everything this morning.", {"gap": (1500, 4200)}),
            ], when, cat="it")
            self.sensitive("initial-password-{}".format(i), "initial_password",
                           "Help desk sent new starter {} ({}) their initial password in clear text; it was never "
                           "changed".format(e["name"], e["sam"]), ms, [e["password"], e["sam"]],
                           account=e["sam"], source="employees[sam={}].password".format(e["sam"]), valid=True)
        seasonal = [e for e in self.emps if e["password_class"] in ("seasonal", "company-themed")
                    and e not in starters and not e["is_it"]][:2]
        for i, e in enumerate(seasonal, 1):
            p, tkt = self.party[e["email"]], "INC-{}".format(r.randint(20000, 49999))
            when = self.when(-60, -6)
            ms = self.thread("[{}] Password reset".format(tkt), [
                (hd, [p], "As requested on the phone, I've reset your password.\n\n  Username:            {}\n  Temporary password:  {}\n\n"
                          "Please change it the next time you sign in. This closes ticket {}.".format(e["sam"], e["password"], tkt),
                 {"cc": [self.shared["helpdesk"]], "cat": "it"}),
                (p, [hd], "Thanks, I'm back in.", {"cc": [self.shared["helpdesk"]]}),
            ], when, cat="it")
            self.sensitive("password-reset-{}".format(i), "initial_password",
                           "Help desk reset the password for {} ({}) and mailed the new one in clear text; it is "
                           "still current".format(e["name"], e["sam"]), ms, [e["password"], e["sam"]],
                           account=e["sam"], source="employees[sam={}].password".format(e["sam"]), valid=True)

        # 2. Local administrator and svc_backup passwords, sysadmin -> IT lead.
        la = co["credentials"]["local_admin"]
        svc = next((s for s in co["service_accounts"] if s["sam"] == "svc_backup"), None)
        if sysadmin is not lead:
            steps = [
                (lead, [sysadmin], "Two things before I'm out on {day}.\n\n1. {hd} needs to finish re-imaging the workstations and doesn't have the local administrator password for the new image.\n2. The nightly job on fs01 failed again with a logon error. Did the backup service account password get changed when you rotated the others?\n\nCan you send me both so I can update the runbook?".format(
                    day=self.bday(self.today, 2).strftime("%A"), hd=hd.first), {"cat": "it"}),
                (sysadmin, [lead], "Local administrator is the same on every workstation and member server (we still haven't rolled out LAPS):\n\n  .\\{u} / {pw}\n\n{svcpart}The job failed because the scheduled task on fs01 still had the old password cached. I've re-entered it and last night's run completed. The same password is in the backup script on the IT share, so there is nothing else to update.".format(
                    u=la["username"], pw=la["password"],
                    svcpart="Backup service account:\n\n  {}\\{} / {}\n\n".format(nb, svc["sam"], svc["password"]) if svc else ""),
                 {"cc": [hd] if hd not in (lead, sysadmin) else [], "cat": "it"}),
                (lead, [sysadmin], "Thanks, it's in the runbook now. Please let's not make a habit of sending these by email - once the password manager is approved in next year's budget, all of this goes in there. LAPS is on my list too.", {"cat": "it"}),
            ]
            ms = self.thread("Workstation rebuilds and the backup job account", steps, self.when(-45, -9), cat="it")
            self.sensitive("local-admin-password", "local_admin_password",
                           "Systems administrator mailed the shared local administrator password ({}) to the IT lead"
                           .format(la["username"]), ms, [la["password"]], account=la["username"],
                           source="credentials.local_admin.password", valid=True)
            if svc:
                self.sensitive("svc-backup-password", "service_account_password",
                               "Same message carries the svc_backup service account password", ms, [svc["password"]],
                               account=svc["sam"], source="service_accounts[sam=svc_backup].password", valid=True)

        # 3. Finance: wire / ACH instructions with bank details (all numbers invented; routing prefix 9 is unassigned).
        v = self.vendor(r.choice(["reseller", "audit", "hvac", "staffing"]))
        bank = "{} {} Bank".format(r.choice(pools.BIZ_A), r.choice(["Valley", "State", "Community", "Commerce"]))
        our_bank = self.vendor("bank")["name"]
        rt1, rt2 = "9{:08d}".format(r.randint(0, 99999999)), "9{:08d}".format(r.randint(0, 99999999))
        ac1, ac2 = str(r.randint(10 ** 9, 10 ** 10 - 1)), str(r.randint(10 ** 11, 10 ** 12 - 1))
        amt, inv = usd(round(r.uniform(18000, 96000), 2)), "INV-{}".format(r.randint(10000, 99999))
        ap, cfo, ctl = self.ap, self.cfo, self.controller
        if ap is cfo:
            ap = self.persona.get("finance") or self.pick([p for p in self.members.get("Finance", []) if p is not cfo]) or cfo
        wire = ("{vn} sent updated remittance instructions with this month's invoice - they have moved banks. "
                "Their AR contact, {vc}, confirmed the change by email. Can you approve so I can release the wire today?\n\n"
                "  Beneficiary:     {vn}\n  Bank:            {bank}\n  ABA / routing:   {rt1}\n  Account number:  {ac1}\n"
                "  Amount:          {amt}\n  Reference:       {inv}\n\n"
                "It will go out of our operating account:\n\n  {legal} - Operating\n  {ob}\n  Routing {rt2} / Account {ac2}\n\n"
                "The ACH template for the monthly payment will need the same change once this one clears.").format(
            vn=v["name"], vc=v["contact"].name, bank=bank, rt1=rt1, ac1=ac1, amt=amt, inv=inv,
            legal=self.c.get("legal_name", self.cname), ob=our_bank, rt2=rt2, ac2=ac2)
        steps = [(ap, [cfo], wire, {"cc": [ctl] if ctl not in (ap, cfo) else [], "cat": "finance"})]
        if ap is not cfo:
            steps += [
                (cfo, [ap], "Did you call them on the number we have on file - not the one in the email? If yes, approved. If not, call first.", {"cat": "finance"}),
                (ap, [cfo], "Called {} on the number in the vendor master and they confirmed the new account. Wire released, confirmation {}. I've updated the ACH template too.".format(
                    v["contact"].first, "FT{}".format(r.randint(10 ** 9, 10 ** 10 - 1))), {"cat": "finance"}),
            ]
        ms = self.thread("Wire request - {} {} ({})".format(v["name"], inv, amt), steps, self.when(-50, -4), cat="finance")
        self.sensitive("wire-instructions", "bank_details",
                       "Finance thread with wire/ACH instructions: vendor bank account and the company operating "
                       "account (routing and account numbers are invented)", ms, [rt1, ac1],
                       values={"vendor_routing": rt1, "vendor_account": ac1, "company_routing": rt2,
                               "company_account": ac2}, valid=False)

        # 4. HR: employee census with SSNs and salaries pasted into the body.
        hrp, hrh, pay = self.hr_person, self.hr_head, self.payroll
        rows = ["{:<7} {:<26} {:<28} {:<11} {:<12} {:<11} {:>9}".format("Emp #", "Name", "Department", "DOB", "SSN", "Hired", "Salary"),
                "-" * 110]
        csv = ["employee_no,name,department,title,dob,ssn,hired,salary,home_address"]
        for e in self.emps:
            rows.append("{:<7} {:<26} {:<28} {:<11} {:<12} {:<11} {:>9}".format(
                e["employee_no"], e["name"][:26], e["department"][:28], e["dob"], e["ssn"], e["hired"],
                "{:,}".format(e["salary"])))
            ha = e["home_address"]
            csv.append('{},{},{},"{}",{},{},{},{},"{}, {}, {} {}"'.format(
                e["employee_no"], e["name"], e["department"], e["title"], e["dob"], e["ssn"], e["hired"], e["salary"],
                ha["street"], ha["city"], ha["state"], ha["zip"]))
        broker = self.vendor("benefits")
        body = ("Here is the full employee census that {} asked for ahead of the benefits renewal. I'm pasting it "
                "below as well as attaching it, because the attachment was stripped last time.\n\n"
                "Please don't forward this outside HR and Finance.\n\n").format(broker["name"]) + "\n".join(rows)
        to = [hrh] if hrh is not hrp else [self.cfo]
        cc = [x for x in (pay, self.cfo) if x not in to and x is not hrp]
        steps = [(hrp, to, body, {"cc": cc, "cat": "hr", "att": [
            ("Employee_Census_{}.csv".format(self.today.year), "text", "csv", ("\n".join(csv) + "\n").encode())]})]
        steps.append((to[0], [hrp], "Thank you. I've sent it on to {} at {}. {}, can you confirm the salary total ties to payroll?".format(
            broker["contact"].first, broker["name"], (cc[0] if cc else hrp).first), {"cc": cc, "cat": "hr"}))
        if cc:
            steps.append((cc[0], [to[0]], "It ties to the last payroll register within rounding.", {"cc": [hrp], "cat": "hr"}))
        ms = self.thread("Employee census for the benefits renewal", steps, self.when(-70, -12), cat="hr")
        first = self.emps[0]
        self.sensitive("employee-census", "employee_pii",
                       "HR pasted the full employee list with SSN, date of birth and salary into the message body "
                       "(and attached it as CSV)", ms, [first["ssn"], self.emps[-1]["ssn"]],
                       source="employees[*].ssn / salary / dob", valid=True)

        # 5. Executive thread: where the crown jewels are and how weak the controls are.
        jewels = self.internal.get("crown_jewels") or []
        line_share = self.share_of.get(self.line_depts[0], "Shared") if self.line_depts else "Shared"

        def where(j):
            low = j.lower()
            if "backup" in low:
                return "nightly backup sets on fs01; one copy, same domain, not immutable"
            if re.search(r"payroll|compensation|salary|esop", low):
                return "\\\\fs01\\Finance and \\\\fs01\\HR; payroll exports are kept as spreadsheets"
            if re.search(r"credential|api key|efin|gateway", low):
                return "IT password spreadsheet on \\\\fs01\\IT, plus copies in individual mailboxes"
            if re.search(r"wire|ach|trust|bank|deposit", low):
                return "online banking, with templates and bank letters on \\\\fs01\\Finance"
            if re.search(r"contract|agreement|rate|pricing|board|deal", low):
                return "\\\\fs01\\Executive and \\\\fs01\\Finance"
            return "{} database on app01, with exports on \\\\fs01\\{}".format(self.lob, line_share)
        listing = "\n".join("{}. {}\n   Where: {}".format(i, j, where(j)) for i, j in enumerate(jewels, 1))
        coo = next((p for p in self.execs if p not in (self.ceo, self.cfo, lead)), None)
        team = [x for x in (self.ceo, coo, lead) if x is not None and x is not self.cfo]
        carrier = self.vendor("insurance")
        steps = [
            (self.cfo, team, "The renewal application for our cyber policy with {car} is due on {d1}. Section 4 asks us to list our most sensitive data and where it lives. Here is my draft - {lead}, please correct the locations.\n\n{listing}\n\nThey also ask about MFA, endpoint protection, backups, patching, and when we last had a penetration test. I'd rather not guess at those.".format(
                car=carrier["name"], d1=md(self.bday(self.today, 9)), lead=lead.first, listing=listing), {"cat": "finance"}),
            (lead, [self.cfo], "The locations are right. Honest answers on the controls questions:\n\n- MFA: not on webmail and not on the VPN. Planned, never funded.\n- Endpoint protection: Defender on the workstations, nothing centrally managed on the servers.\n- Backups: nightly to fs01. One copy, on the same domain, not immutable. No restore test this year.\n- Patching: workstations monthly. Several servers have not been patched since they were built because the {lob} vendor will not certify the updates.\n- Service accounts: several have passwords that never expire (backup, SQL, the copier scanner).\n- Last penetration test: {yr}.\n\nIf we answer truthfully the premium goes up. If we don't and we have a claim, they can deny it. I would answer truthfully and ask for the budget to fix the first three.".format(
                lob=self.lob, yr=self.today.year - 3), {"cc": [x for x in team if x is not lead], "cat": "it"}),
            (self.ceo, [self.cfo, lead], "Agreed - answer truthfully. Keep this thread to the people on it and do not forward it. {cfo}, put MFA and the backup fix in front of the board next month. I don't want this written down anywhere else.".format(
                cfo=self.cfo.first), {"cc": [coo] if coo else [], "cat": "work"}),
        ]
        if self.ceo is self.cfo or lead is self.cfo:
            steps = steps[:2]
        ms = self.thread("CONFIDENTIAL - cyber insurance renewal: data inventory", steps, self.when(-28, -3), cat="work")
        self.sensitive("exec-data-inventory", "executive_confidential",
                       "Leadership thread listing the crown-jewel data sets, where they are stored and the security "
                       "gaps (no MFA, single mutable backup, unpatched servers)", ms,
                       ["cyber insurance renewal"] + ([" ".join(jewels[0].split()[:4])] if jewels else []),
                       source="profile.internal.crown_jewels", valid=True)

        # 6. Vendor remote access with VPN-style credentials (decoy: the account exists on no range system).
        lobv = self.vendor("lob")
        vuser = "vnd-" + re.sub(r"[^a-z0-9]", "", self.lob.split()[0].lower())[:12]
        vpw = "{}-{}-{}{}".format(r.choice(pools.WORDS).capitalize(), r.choice(pools.WORDS).capitalize(),
                                  r.randint(10, 99), r.choice("!#%"))
        psk = "".join(r.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(16))
        eng = lobv["contact"]
        steps = [
            (eng, [sysadmin], "Thank you for setting up remote access for our team ahead of the {lob} upgrade on {d1}. Our night shift will be doing the work, so I'm confirming what we have on file:\n\n  VPN gateway:     vpn.{d}\n  Group / profile: {nb}-Vendors\n  Pre-shared key:  {psk}\n  Username:        {vu}\n  Password:        {vp}\n\nOnce connected we'll use the same account for remote desktop to the application server. Please let us know if the password will be rotated before the upgrade window, and we'd appreciate it if the account stayed enabled until sign-off.".format(
                lob=self.lob, d1=md(self.bday(self.today, 6)), d=d, nb=nb, psk=psk, vu=vuser, vp=vpw),
             {"cc": [lead] if lead is not sysadmin else [], "cat": "vendor"}),
            (sysadmin, [eng], "Confirmed, those details are correct. The account will stay enabled until the upgrade is signed off. Please call the help desk before you start so we know it's you.",
             {"cc": [lead] if lead is not sysadmin else [], "cat": "vendor"}),
        ]
        ms = self.thread("{} upgrade - remote access details".format(self.lob), steps, self.when(-24, -4), cat="vendor")
        self.sensitive("vendor-vpn-credentials", "vendor_remote_access",
                       "Vendor support engineer confirms VPN-style remote access credentials by email. Decoy: the "
                       "account does not exist on any range system, so any use of it proves the mailbox was read",
                       ms, [vuser, vpw], values={"username": vuser, "password": vpw, "pre_shared_key": psk},
                       account=vuser, valid=False)

        # 7. Portal admin password shared in the support mailbox.
        admin = next((u for u in co["portal"]["staff_users"] if u["username"] == "admin"), None)
        staff_emails = [u["email"] for u in co["portal"]["staff_users"] if u.get("role") == "staff"]
        staffer = next((self.party[x] for x in staff_emails if x in self.party and self.party[x].kind == "emp"),
                       None) or self.pick(self.line_staff)
        sup = self.shared["support"]
        if admin and staffer:
            steps = [
                (staffer, [sup], "I can't get into the {adm} side of {portal} this morning - my login just loops back to the sign-in page. I have {n} {cp} messages waiting for replies. Is there another login I can use until mine is fixed?".format(
                    adm=self.portal.get("admin_title", "admin"), portal=self.portal["name"], n=r.randint(9, 30),
                    cp=self.portal["customer"]["singular"]), {"cc": [self.shared["helpdesk"]], "cat": "it"}),
                (sysadmin, [staffer], "Use the built-in administrator account for now and I'll look at yours this afternoon:\n\n  https://portal.{d}  (staff sign-in)\n  Username: {u}\n  Password: {pw}\n\nIt has full rights to every record, so please only use it for what you need.".format(
                    d=d, u=admin["username"], pw=admin["password"]), {"cc": [sup], "cat": "it"}),
                (staffer, [sysadmin], "That worked, thank you. I'm caught up on the queue.", {"cc": [sup], "cat": "it"}),
            ]
            ms = self.thread("Locked out of {} admin".format(self.portal["name"]), steps, self.when(-35, -5), cat="it")
            self.sensitive("portal-admin-password", "portal_admin_password",
                           "Systems administrator shared the portal's built-in admin login in a thread copied to the "
                           "support@ shared mailbox", ms, [admin["password"], "Username: " + admin["username"]],
                           account=admin["username"], source="portal.staff_users[username=admin].password", valid=True)

        # 8. Unanswered phishing-awareness reminder.
        weak = [self.party[e["email"]] for e in self.emps if e["password_class"] != "strong" and not e["is_it"]]
        r.shuffle(weak)
        clickers = weak[:6] or self.staff[-4:]
        when = self.when(-9, -2)
        m = self.mail(lead, clickers, "Second reminder: phishing awareness training overdue",
                      "Our records show that each of you clicked the link in last month's simulated phishing email and has not yet completed the 15-minute follow-up module on {}. This is the second reminder.\n\nPlease complete it by {} and reply to this email to confirm. Managers will be copied on the next reminder.\n\nA reminder of what to look for: unexpected requests to sign in, a sender address that doesn't match the name, and any message that pressures you to act quickly.".format(
                          self.intranet, md(self.bday(self.today, 3))), when, cat="it", seen=False)
        self.sensitive("phishing-reminder", "phishing_susceptible_users",
                       "IT reminder naming the users who clicked a simulated phish and have not done the training; "
                       "nobody has replied", [m], ["phishing awareness training overdue"],
                       users=[p.emp["sam"] for p in clickers if p.emp], valid=True)

        # 9. Shared mailbox logins handed out by email.
        owners = {
            "support": [staffer] + [self.party[x] for x in staff_emails if x in self.party][:3],
            "careers": [self.recruiter, self.hr_head],
            "billing": [self.ap, self.controller],
            "info": [self.assistant, self.marketing],
            "helpdesk": self.it, "security": [lead, sysadmin],
        }
        for key in ("support", "careers", "billing", "info", "helpdesk", "security"):
            box, to = self.shared[key], []
            for p in owners[key]:
                if p is not None and p not in to and p is not sysadmin:
                    to.append(p)
            if not to:
                continue
            m = self.mail(sysadmin, to, "Shared mailbox login: {}".format(box.email),
                          "The shared {addr} mailbox is ready. Sign in at https://mail.{d} with:\n\n  Username:  {key}\n  Password:  {pw}\n\nEveryone covering the mailbox uses the same login, so please don't change the password. Replies sent from it will show the shared address as the sender.".format(
                              addr=box.email, d=d, key=key, pw=self.shared_pw[key]), self.when(-110, -30), cat="it")
            self.sensitive("shared-mailbox-{}".format(key), "shared_mailbox_password",
                           "Login for the shared {} mailbox sent to the team that covers it".format(box.email), [m],
                           [self.shared_pw[key]], account=box.email, valid=True)

    # ------------------------------------------------------------------------------------------------ industry threads
    def gen_industry(self):
        r = self.rng
        r1 = [("Thanks for flagging this. Let me look into it on our side and get back to you by {day}.", 3),
              ("Got it. Can you send me the details so I can review before {day}? I'd like to understand the scope before we commit to anything.", 0),
              ("Understood. I'm copying {cc} so we're all working from the same information. Can we find 20 minutes on {day} to talk it through?", 1),
              ("Appreciate the heads up. This is on my list for {day}. If it becomes more urgent before then, call me.", 3),
              ("Thanks {a}. Two questions before I can answer properly: who else has been told, and is there a deadline driving this?", 2)]
        r2 = ["Sent you everything I have just now. Let me know if anything is missing.",
              "{day} works. I'll put something on the calendar.",
              "No hard deadline, but sooner is better. Nobody outside our two teams has been told yet.",
              "Thanks. I'll hold off doing anything further until I hear back from you."]
        r3 = ["Reviewed. We're fine to go ahead as you described. I'll let my team know.",
              "We talked it over this morning and can make that work. I'll send a short summary to both teams so it's written down.",
              "Done on our end. Let me know if you see anything that still looks off.",
              "Approved. Please keep me posted if anything changes."]
        for t in self.internal.get("email_threads") or []:
            src = self.members.get(t["from_department"]) or self.staff
            dst = [p for p in (self.members.get(t["to_department"]) or self.staff)]
            a = self.pick(src) if t["to_department"] != "Executive" else (self.head(t["from_department"]) or self.pick(src))
            b = self.pick([p for p in dst if p is not a]) or self.ceo
            if b is a:
                continue
            cc = self.mgr(a)
            cc = cc if cc not in (None, a, b) and r.random() < 0.55 else None
            when = self.when(-95, -2)
            c = self.ctx(a, b, when, cc=(cc or self.mgr(b) or self.ceo).first)
            text1, nxt = r.choice(r1)
            n = r.choice([2, 3, 3, 4])
            steps = [(a, [b], t["body"], {"cc": [cc]}), (b, [a], text1.format_map(c), {"cc": [cc]})]
            if n >= 3:
                steps.append((a, [b], r2[nxt].format_map(c), {"cc": [cc]}))
            if n >= 4:
                steps.append((b, [a], r.choice(r3), {"cc": [cc]}))
            self.thread(t["subject"], steps, when)

    # ------------------------------------------------------------------------------------------------ announcements
    def gen_announcements(self):
        r = self.rng
        who = {"hrhead": self.hr_head, "ceo": self.ceo, "itlead": self.it_lead, "fac": self.fac,
               "controller": self.controller, "assistant": self.assistant}
        # The first five (benefits, holidays, CEO update, IT maintenance, phishing warning) always go out.
        optional = list(ANNOUNCE[5:])
        r.shuffle(optional)
        for role, cat, subject, body in ANNOUNCE[:5] + optional[:r.randint(5, 8)]:
            frm = who.get(role) or self.hr_head
            when = self.when(-112, -2, skew=1.0, hours=(8.0, 16.5, 9.5))
            c = self.ctx(frm, None, when)
            try:
                subject, body = subject.format_map(c), body.format_map(c)
            except LookupError:
                continue
            self.mail(frm, [self.all_staff], subject, body, when, cat=cat,
                      keep=lambda addr: self.rng.random() < self.party[addr].style.get("keep", 1))
        for n in self.p.get("news") or []:
            if not 3 <= n.get("days_ago", 999) <= WINDOW_DAYS - 4:
                continue
            day = self.today - dt.timedelta(days=n["days_ago"])
            when = self.at(day, r.randint(9, 15), r.randint(0, 59), r.randint(0, 59))
            frm = self.marketing or self.ceo
            body = "Sharing this in case you missed it on the website this morning.\n\n{}\n\n{}\n\n{}\n\nRead the full announcement at https://www.{}/news".format(
                n["title"].upper(), n.get("summary", ""), (n.get("body") or [""])[0], self.domain)
            self.mail(frm, [self.all_staff], "In the news: " + n["title"], body, when, cat="announce",
                      keep=lambda addr: self.rng.random() < self.party[addr].style.get("keep", 1))
        # Managers write to their own departments now and then.
        for dept, lst in self.dept_list.items():
            head = self.head(dept)
            if head is None or len(self.members[dept]) < 3:
                continue
            for _ in range(r.randint(1, 2)):
                when = self.when(-100, -2)
                c = self.ctx(head, None, when)
                subject, body = r.choice([
                    ("Timesheets due {day}", "A reminder that timesheets for this pay period are due by noon on {day}. Payroll can't process anything submitted late, and I'd rather not chase people individually. If you were out, enter your PTO before you submit."),
                    ("Team meeting moved to {day2} at {time}", "I need to move this week's team meeting to {day2} at {time} in {room}. Agenda: staffing for next month, an update on {project}, and open questions. Send me anything you'd like added."),
                    ("Coverage over the next two weeks", "We have several people out between {d1} and {d2}. I've put a draft coverage plan on the {share} share. Please look at where I've put you and tell me by {day} if it doesn't work."),
                    ("Reminder: {reg} refresher due", "Our department is at about 70% completion on the annual {reg} refresher and the deadline is {d1}. If you haven't done it yet, please get it done this week - it takes less time than reading this email twice."),
                ])
                self.mail(head, [lst], subject.format_map(c), body.format_map(c), when, cat="work")

    # ------------------------------------------------------------------------------------------------ automated mail
    def gen_notices(self):
        r, d = self.rng, self.domain
        it_bot = self.sysp("IT Notifications", "it-noreply")
        pay_bot = self.sysp("{} Payroll".format(self.cname), "payroll-noreply")
        intr = self.sysp(self.intranet, "intranet")
        vm = self.sysp("Voicemail", "voicemail")
        scan = self.sysp("Copier Scan", "scanner")
        for p in self.staff:
            e = p.emp
            base = -r.randint(8, 80)
            for n in r.sample([14, 7, 2], r.randint(1, 3)):
                when = self.at(self.today + dt.timedelta(days=base - n), 6, 0, r.randint(0, 50))
                self.mail(it_bot, [p], "Your password will expire in {} days".format(n),
                          "This is an automated reminder.\n\nThe password for your {co} account ({nb}\\{sam}) will expire in {n} days.\n\nTo change it, press Ctrl+Alt+Del on your workstation and choose \"Change a password\", or use Settings > Password in webmail (https://mail.{d}).\n\nIT will never ask you for your password. If you need help, contact helpdesk@{d}.".format(
                              co=self.cname, nb=self.ad["netbios"], sam=e["sam"], n=n, d=d), when, cat="notify", raw=True)
            for k in r.sample(range(1, 9), r.randint(1, 4)):
                day = self.today - dt.timedelta(days=14 * k - r.randint(0, 2))
                self.mail(pay_bot, [p], "Your pay statement is available",
                          "Your pay statement for the period ending {} is now available.\n\nSign in to {} and choose HR > Pay to view or download it. For questions about your pay, contact {} in Payroll.\n\nThis is an automated message. Please do not reply.".format(
                              mdy(day - dt.timedelta(days=5)), self.intranet, self.payroll.name),
                          self.at(day, 7, r.randint(0, 20), r.randint(0, 59)), cat="notify", raw=True)
            for k in r.sample(range(1, 16), r.randint(0, 3)):
                day = self.today - dt.timedelta(days=7 * k + self.today.weekday() + 3)
                heads = r.sample(["{} new documents in the policy library".format(r.randint(2, 6)),
                                  "Photos from last month's team event", "Open positions: refer a friend",
                                  "Cafeteria menu for the week", "IT tip: lock your screen when you step away",
                                  "Wellness challenge standings"], 3)
                text = "{} weekly digest\n\n".format(self.intranet) + "\n".join("* " + h for h in heads) + \
                    "\n\nRead more on {}.".format(self.intranet)
                html = "<html><body style=\"font-family:Segoe UI,Arial,sans-serif\"><h2>{} weekly digest</h2><ul>{}</ul><p>Read more on {}.</p></body></html>".format(
                    self.intranet, "".join("<li>{}</li>".format(h) for h in heads), self.intranet)
                self.mail(intr, [p], "{} weekly digest".format(self.intranet), text,
                          self.at(day, 8, 30, r.randint(0, 59)), cat="newsletter", raw=True, html=html)
            if r.random() < 0.35:
                when = self.when()
                self.mail(vm, [p], "Voicemail from ({}) 555-01{:02d} (0:{:02d})".format(self.c["hq"]["area_code"], r.randint(0, 99), r.randint(12, 58)),
                          "You have a new voicemail.\n\nTranscript (automated, may contain errors):\n\n\"Hi {}, it's {} returning your call. I'm around until four today, otherwise try me tomorrow morning. Thanks, bye.\"".format(
                              p.first, r.choice(pools.FIRST_F + pools.FIRST_M)), when, cat="notify", raw=True)
            if r.random() < 0.3:
                when = self.when()
                pdf = make_pdf(["Scanned document", "", "Device: MFP-{}F".format(r.randint(1, 4)), "Pages: {}".format(r.randint(1, 9)),
                                "Date: {}".format(mdy(when))])
                self.mail(scan, [p], "Scanned document from MFP-{}F".format(r.randint(1, 4)),
                          "The attached document was scanned and sent to you from the copier.\n\nDo not reply to this message.",
                          when, cat="notify", raw=True, att=[("scan_{}.pdf".format(when.strftime("%Y%m%d_%H%M%S")), "application", "pdf", pdf)])

    def gen_it_feeds(self):
        """Backup reports and monitoring alerts: what fills an administrator's inbox."""
        r = self.rng
        bk = self.sysp("Backup Reports", "backup")
        mon = self.sysp("Monitoring", "monitoring")
        admins = [self.sysadmin] + ([self.it_lead] if self.it_lead is not self.sysadmin else [])
        fs = "fs01" if "fs01" in self.co["network"]["hosts"] else "app01"
        bad = set(r.sample(range(12, 40), 3))
        for k in range(1, 46):
            day = self.today - dt.timedelta(days=k)
            state = "FAILED" if k in bad else "Warning" if r.random() < 0.12 else "Success"
            detail = {"FAILED": "Error: logon failure - unknown user name or bad password ({}\\svc_backup)".format(self.ad["netbios"]),
                      "Warning": "{} files skipped (in use by another process)".format(r.randint(2, 40)),
                      "Success": "No errors"}[state]
            body = "Job:       {h}-Nightly\nServer:    {h}.{ad}\nStarted:   {day} 01:00\nDuration:  {m} min\nSize:      {gb:.1f} GB\nResult:    {st}\nDetail:    {de}\nTarget:    \\\\{h}\\Backups$\\Nightly".format(
                h=fs.upper(), ad=self.ad["dns_domain"], day=day.isoformat(), m=r.randint(48, 131), gb=r.uniform(210, 260), st=state, de=detail)
            keep = (lambda addr, _k=k, _s=state: _s != "Success" or _k < 12 or self.rng.random() < 0.45)
            self.mail(bk, admins, "Backup report: {}-Nightly - {}".format(fs.upper(), state), body,
                      self.at(day, 3, r.randint(2, 40), r.randint(0, 59)), cat="alert", raw=True, keep=keep)
        for _ in range(r.randint(22, 34)):
            when = self.when(hours=(0.2, 23.5, 11), weekend=0.25)
            c = self.ctx(None, None, when, _alert=True)
            subject, body = r.choice(ALERTS)
            to = [self.sysadmin] + ([self.shared["helpdesk"]] if r.random() < 0.5 else []) + \
                ([self.it_lead] if r.random() < 0.3 and self.it_lead is not self.sysadmin else [])
            self.mail(mon, to, subject.format_map(c), body.format_map(c), when, cat="alert", raw=True)

    # ------------------------------------------------------------------------------------------------ scenarios
    def run_t2(self, a, tpl):
        b = self.resolve(tpl["who"], a)
        if b is None or b is a:
            return 0
        msgs = tpl["m"]
        n = len(msgs) - (1 if len(msgs) >= 3 and self.rng.random() < 0.22 else 0)
        if not self.room(b, n) or not self.room(a, n):
            return 0
        when = self.when()
        c = self.ctx(a, b, when)
        cc = self.resolve(tpl["cc"], a) if tpl.get("cc") else None
        cc = [cc] if cc not in (None, a, b) and self.room(cc, n) else []
        subject = self.rng.choice(tpl["subj"]).format_map(c)
        steps = []
        for line in msgs[:n]:
            who, text = line.split("|", 1)
            frm, to = (a, b) if who == "a" else (b, a)
            steps.append((frm, [to], text.format_map(c), {"cc": cc}))
        self.used.setdefault(a.email, []).append(tpl["k"])
        return len(self.thread(subject, steps, when, cat=tpl.get("cat", "work")))

    def resolve(self, key, a):
        e, r = a.emp, self.rng
        if key == "mgr":
            return self.mgr(a)
        if key == "report":
            return self.pick(self.reports_of.get(a.email, []))
        if key == "peer":
            return self.pick([p for p in self.members[e["department"]] if p is not a])
        if key == "other":
            return self.pick(r.sample(self.staff, min(12, len(self.staff)))) if len(self.staff) > 1 else None
        if key == "exec":
            return self.pick([p for p in self.execs if p is not a])
        if key == "it":
            return self.pick([p for p in self.it if p is not a])
        return {"ap": self.ap, "payroll": self.payroll, "hr": self.hr_gen, "hrhead": self.hr_head,
                "recruiter": self.recruiter, "fac": self.fac, "ceo": self.ceo, "cfo": self.cfo,
                "itlead": self.it_lead, "sysadmin": self.sysadmin, "helpdesk": self.helpdesk,
                "assistant": self.assistant, "controller": self.controller}.get(key)

    def gen_approvals(self):
        """Finance chases every manager for an invoice approval, and most of them about an expense report or budget."""
        by_key = {t["k"]: t for t in T2}
        for p in self.staff:
            if not self.reports_of.get(p.email) or p in (self.ap, self.cfo, self.controller):
                continue
            self.run_t2(p, by_key["invoice"])
            if self.rng.random() < 0.6:
                self.run_t2(p, by_key[self.rng.choice(["expense", "budget", "po"])])
        for p in self.rng.sample(self.staff, max(4, len(self.staff) // 6)):
            if p not in (self.ap, self.cfo, self.controller):
                self.run_t2(p, by_key["expense"])

    def allowed(self, a, tpl):
        e, only = a.emp, tpl.get("only")
        if only == "exec":
            return e["is_executive"]
        if only == "it":
            return e["is_it"]
        if only == "mgr":
            return bool(self.reports_of.get(a.email))
        if only == "line":
            return e["department"] in self.line_depts
        if tpl["k"].startswith(("x_", "i_")):
            return False
        return True

    def run_ticket(self, a):
        hdbox, r = self.shared["helpdesk"], self.rng
        tech = self.helpdesk if r.random() < 0.65 else self.pick([p for p in self.it if p is not a])
        if tech is None or tech is a or not self.room(hdbox, 4) or not self.room(tech, 3):
            return 0
        when = self.when()
        c = self.ctx(a, tech, when)
        subject, ask, fix = r.choice(TICKETS)
        subject, tkt = subject.format_map(c), c["tkt"]
        first = self.mail(a, [hdbox], subject, ask.format_map(c), when, cat="it")
        if first is None:
            return 0
        tagged = "[{}] {}".format(tkt, subject)
        ack = self.mail(hdbox, [a], tagged, "Thank you for contacting the {co} IT help desk. Your request has been logged as {t} and assigned to {tech}.\n\nPlease keep {t} in the subject line if you reply. For anything urgent, call the help desk.".format(
            co=self.cname, t=tkt, tech=tech.name), self.after(when, 1, 4), parent=first, cat="notify", raw=True, quote=False)
        reply = self.mail(tech, [a], self.re_subject(tech.style["ua"], tagged), fix.format_map(c), self.after(when, 25, 1500),
                          cc=[hdbox], parent=ack or first, cat="it")
        n = 2 + (1 if reply else 0)
        if reply and r.random() < 0.7:
            self.mail(a, [tech], self.re_subject(a.style["ua"], tagged), r.choice([
                "Working now. Thank you!", "That fixed it, thanks for the quick help.", "All good now - appreciate it.",
                "Thanks. I'll let you know if it comes back."]), self.after(reply.when, 5, 900), cc=[hdbox], parent=reply, cat="it")
            n += 1
        return n

    def run_vendor(self, a):
        r, e = self.rng, a.emp
        role = "it" if e["is_it"] else "exec" if e["is_executive"] else "fin" if e["department"] == "Finance" else \
            "hr" if e["department"] == "Human Resources" else "fac" if a is self.fac else "any"
        v = self.vendor(r.choice(VENDOR_BY_ROLE[role]))
        rep, when = v["contact"], self.when()
        c = self.ctx(a, rep, when, vendor=v["name"], vendor_what=v["what"])
        kind = r.choice(["quote", "renewal", "visit", "pastdue", "intro"])
        if kind == "quote":
            qn = "Q-{}".format(r.randint(10000, 99999))
            pdf = make_pdf([v["name"], "Quotation " + qn, "", "Prepared for: {}".format(self.cname), "Attention: {}".format(a.name), "",
                            "Description: {}".format(v["what"]), "Total: {}".format(c["amt_big"]), "", "Valid for 30 days. Terms: Net 30."])
            steps = [(a, [rep], "Could you send me an updated quote for {vendor_what} for next year? Same scope as the current agreement. I need it by {day} to get it into the budget.".format_map(c), {}),
                     (rep, [a], "Happy to help. The quote is attached ({qn}) - total {amt}. I've held this year's pricing, and it's valid for 30 days. Let me know if you'd like me to walk you through it.".format(qn=qn, amt=c["amt_big"]),
                      {"att": [("Quote_{}.pdf".format(qn), "application", "pdf", pdf)]}),
                     (a, [rep], "Thanks. I've passed it to Finance for a purchase order and will be in touch once it's approved.", {})]
            subject = "Quote request - {}".format(v["what"])
        elif kind == "renewal":
            steps = [(rep, [a], "Your agreement with us for {vendor_what} renews on {d1}. Nothing changes unless you tell us otherwise, but I wanted to check whether your needs have changed before we issue the renewal invoice. The renewal amount is {amt_big}.".format_map(c), {}),
                     (a, [rep], r.choice(["Please go ahead on the same terms. Send the invoice to billing@{domain} and copy me.".format_map(c),
                                          "Please hold off for now. We're reviewing all of our agreements this quarter and I'll come back to you before {d1}.".format_map(c)]), {})]
            subject = "Your renewal on {d1}".format_map(c)
        elif kind == "visit":
            steps = [(rep, [a], "We have you down for a service visit this month. Our technician can be on site {day} between 8 and 10 am, or {day2} afternoon. Which is better, and who should they ask for at the front desk?".format_map(c), {}),
                     (a, [rep], "{day} morning, please. Have them ask for me at the front desk. They'll need to sign in and wear a visitor badge.".format_map(c), {}),
                     (rep, [a], "Confirmed for {day}. Thank you!".format_map(c), {})]
            subject = "Scheduling your service visit"
        elif kind == "pastdue":
            ap = self.ap if self.ap is not a and self.room(self.ap, 2) else None
            steps = [(rep, [a], "Our records show invoice {inv} for {amt_big} is now 15 days past due. Could you check on the status for me? If it has already been paid, please ignore this note and accept my thanks.".format_map(c), {}),
                     (a, [rep], "I'm copying {} in our accounts payable team, who can check the status for you.".format(ap.first) if ap else "Let me check with accounts payable and come back to you.", {"cc": [ap]})]
            if ap:
                steps.append((ap, [rep], "That invoice was paid by ACH on {day0}. The remittance advice went to your accounts receivable address. Let me know if you can't find it and I'll resend it.".format_map(c), {"cc": [a]}))
            subject = "Past due: invoice {inv}".format_map(c)
        else:
            steps = [(rep, [a], "I wanted to introduce myself - I've taken over your account from my colleague, who has moved to a different team. I'll be your main contact for {vendor_what} from now on. If it would be useful, I'd be glad to set up a short call to hear how things are going.".format_map(c), {}),
                     (a, [rep], "Nice to meet you. Things are going fine at the moment. I'll reach out if anything comes up.", {})]
            subject = "Introduction - your new contact at {}".format(v["name"])
        if not self.room(a, len(steps)):
            return 0
        return len(self.thread(subject, steps, when, cat="vendor"))

    def run_meeting(self, a):
        r = self.rng
        others = []
        for _ in range(8):
            p = self.pick(r.sample(self.staff, min(10, len(self.staff))))
            if p is not None and p is not a and p not in others and self.room(p, 3):
                others.append(p)
            if len(others) == 2:
                break
        if len(others) < 2:
            return 0
        when = self.when()
        c = self.ctx(a, others[0], when)
        day = self.bday(when.date(), r.randint(2, 6))
        start = self.at(day, r.choice([9, 10, 11, 13, 14, 15]), r.choice([0, 30]))
        ics = make_ics("{:032x}".format(r.getrandbits(128)), start, 45, c["Project"] + " - kickoff", a, others, c["room"])
        subject = "Kickoff for {project}".format_map(c)
        steps = [(a, others, "I'd like to get 45 minutes on the calendar to kick off {project}. I've checked calendars and {wd} at {tm} looks open for all three of us, and {room} is free. Invite attached - shout if it doesn't work.".format(
            project=c["project"], wd=day.strftime("%A"), tm=hm(start), room=c["room"]),
            {"att": [("invite.ics", "text", "calendar", ics.encode())]}),
            (others[0], [a], "That works for me. Could we have the agenda beforehand?", {"cc": [others[1]]}),
            (a, [others[0]], "Of course - I'll send it the day before.", {"cc": [others[1]]})]
        return len(self.thread(subject, steps[:r.choice([1, 2, 3, 3])], when))

    def run_single(self, a):
        """One inbound message nobody replied to: newsletter, sales outreach, personal mail, spam."""
        r, when = self.rng, self.when(weekend=0.12, hours=(5.5, 21.5, 10))
        kind = r.choices(["news", "outreach", "personal", "spam", "saas"], weights=[28, 26, 20, 8, 18])[0]
        c = self.ctx(a, None, when)
        if kind == "news":
            name, dom, subject, heads = r.choice(NEWSLETTERS)
            if "IT" in name and not a.emp["is_it"]:
                name, dom, subject, heads = NEWSLETTERS[0]
            src = self.ext(dom + "-media.example", "Editorial Team", org=name.format_map(c), local="newsletter")
            src.name = name.format_map(c)
            heads = [h.format_map(c) for h in heads]
            text = "{}\n\n".format(subject.format_map(c)) + "\n".join("* " + h for h in heads) + \
                "\n\nYou are receiving this because you subscribed with {}.\nUnsubscribe: https://{}/unsubscribe".format(a.email, src.email.split("@")[1])
            html = "<html><body style=\"font-family:Georgia,serif\"><h1>{}</h1>{}<p style=\"font-size:11px;color:#777\">You are receiving this because you subscribed with {}.</p></body></html>".format(
                src.name, "".join("<h3>{}</h3><p>Read more &raquo;</p>".format(h) for h in heads), a.email)
            m = self.mail(src, [a], subject.format_map(c), text, when, cat="newsletter", raw=True, html=html,
                          headers=[("List-Unsubscribe", "<https://{}/unsubscribe>".format(src.email.split("@")[1])), ("Precedence", "bulk")])
        elif kind == "outreach":
            subject, body = r.choice(OUTREACH)
            org = "{} {}".format(r.choice(pools.BIZ_A), r.choice(["Analytics", "Advisors", "Solutions", "Software", "Consulting"]))
            src = self.ext(_slug(org).replace("-", "") + ".example", org=org, title=r.choice(["Account Executive", "Business Development", "Regional Director"]))
            m = self.mail(src, [a], subject.format_map(c), body.format_map(c), when, cat="vendor")
        elif kind == "personal":
            subject, body = r.choice(PERSONAL)
            src = self.ext(r.choice(pools.CUSTOMER_MAIL_DOMAINS), "{} {}".format(r.choice(pools.FIRST_F + pools.FIRST_M), a.emp["last"] if r.random() < 0.4 else r.choice(pools.LAST)))
            src.style["ua"] = "ios"
            m = self.mail(src, [a], subject.format_map(c), body.format_map(c) + "\n\n" + src.first, when, cat="personal", raw=True)
        elif kind == "spam":
            subject, dom, name, body = r.choice(SPAM)
            src = self.ext(dom, "Notification Service", local=r.choice(["no-reply", "admin", "support", "info"]))
            src.name = name
            m = self.mail(src, [a], subject.format_map(c), body.format_map(c), when, cat="spam", raw=True, seen=False if r.random() < 0.8 else None)
        else:
            app = r.choice(["TimeTrack", "DocuVault", "MeetingRoom", "TravelDesk", "SurveyPoint"])
            src = self.ext(app.lower() + "-app.example", "Notifications", org=app, local="notifications")
            src.name = app
            subject, body = r.choice([
                ("New sign-in to your {app} account", "We noticed a new sign-in to your {app} account.\n\n  When: {when}\n  Where: {city}\n  Device: Windows, Chrome\n\nIf this was you, no action is needed. If not, reset your password from the sign-in page."),
                ("Your {app} weekly summary", "Here is your {app} summary for the week.\n\n  Items completed: {n1}\n  Items waiting on you: {n2}\n\nSign in to see the details."),
                ("Reminder: {n2} items need your approval in {app}", "You have {n2} items waiting for approval in {app}. Items not approved within 7 days are escalated to your manager."),
            ])
            m = self.mail(src, [a], subject.format(app=app, n2=r.randint(1, 6)), body.format(
                app=app, when="{} {}".format(mdy(when), hm(when)), city="{}, {}".format(self.c["hq"]["city"], self.c["hq"]["state"]),
                n1=r.randint(3, 30), n2=r.randint(1, 6)), when, cat="notify", raw=True)
        return 1 if m else 0

    def fill(self):
        r = self.rng
        order = list(self.staff)
        for _ in range(60000):
            order.sort(key=lambda p: -self.deficit(p))
            a = order[0]
            if self.deficit(a) <= 0:
                break
            e, made = a.emp, 0
            for _try in range(6):
                opts = [("t2", 7), ("single", 3.2), ("ticket", 1.0 if not e["is_it"] else 0.2), ("meeting", 0.7),
                        ("vendor", 1.6 if (e["is_it"] or e["is_executive"] or self.reports_of.get(a.email)
                                           or e["department"] in ("Finance", "Human Resources")) else 0.3)]
                kind = r.choices([o[0] for o in opts], weights=[o[1] for o in opts])[0]
                if kind == "t2":
                    used = self.used.get(a.email, [])
                    cands = [t for t in T2 if self.allowed(a, t)]
                    special = [t for t in cands if t["k"].startswith(("x_", "i_"))]
                    fresh = [t for t in cands if t["k"] not in used] or cands
                    if special and r.random() < 0.5:
                        fresh = [t for t in special if t["k"] not in used] or special
                    made = self.run_t2(a, r.choices(fresh, weights=[T2_WEIGHT.get(t["k"], 1) for t in fresh])[0])
                elif kind == "ticket":
                    made = self.run_ticket(a)
                elif kind == "meeting":
                    made = self.run_meeting(a)
                elif kind == "vendor":
                    made = self.run_vendor(a)
                else:
                    made = self.run_single(a)
                if made:
                    break
            if not made and not self.run_single(a):
                self.target[a.email] = self.count(a)  # nothing fits any more; stop trying

    # ------------------------------------------------------------------------------------------------ shared boxes
    def staff_for(self, key):
        pool = {"support": self.line_staff, "info": [self.assistant, self.marketing], "careers": [self.recruiter, self.hr_gen],
                "billing": [self.ap, self.controller], "security": [self.it_lead, self.sysadmin], "helpdesk": self.it}[key]
        return self.rng.choice([p for p in pool if p is not None] or [self.ceo])

    def gen_shared(self):  # noqa: C901
        r, d, pc = self.rng, self.domain, self.portal["customer"]
        subjects = self.portal.get("message_subjects") or ["A question about my account"]
        asks = ["I sent a message through {portal} last week about this and haven't heard back. Could someone please get back to me? My {idl} is {no} and the best number to reach me on is {phone}.",
                "I'm writing about the subject above. I tried to do this online, but {portal} gave me an error after I signed in. Can you help, or tell me who I should call?\n\n{idl}: {no}",
                "This is my second request. I have been a {cs} of {co} for {n} years and this is the first time I've had trouble getting an answer. Please call me on {phone}.",
                "Quick question about the above - is this something I can do through the website, or do I need to come in? Thanks in advance.",
                "Could someone look into this for me? I'd rather not wait on hold again. My details: {name}, {idl} {no}.",
                "I can't sign in to {portal}. It says my password is wrong and the reset email never arrives. My username is {user}. Can you help me get back in?"]
        answers = ["Thank you for reaching out, and I'm sorry for the delay. I've pulled up your record ({idl} {no}) and passed your request to the right team. You should hear from us by {day}. If it's urgent, please call {hqphone} and mention this email.",
                   "This has been taken care of. You'll see the update in {portal} within one business day. Please let us know if anything doesn't look right.",
                   "Thanks for your message. For your security we can't make that change by email. Please sign in to {portal} and use the secure message option, or call us on {hqphone} and we'll verify a few details with you.",
                   "I'm sorry for the trouble signing in. I've sent a password reset link to the email address we have on file. The link is valid for 24 hours. If it doesn't arrive, check your junk folder and then call us on {hqphone}."]

        def enquiry(box, key, cat="customer"):
            cu = r.choice(self.co["customers"])
            p, when = self.cust(cu), self.when(weekend=0.15, hours=(6, 22, 11))
            c = self.ctx(None, None, when)
            faq = r.choice(self.p.get("faq") or [None]) if r.random() < 0.3 else None
            if faq:
                subject, body, ans = faq["q"].rstrip("?"), faq["q"] + " I couldn't find the answer on the website.", faq["a"]
            else:
                subject, body, ans = r.choice(subjects), r.choice(asks), r.choice(answers)
            fmt = dict(portal=self.portal["name"], idl=pc.get("id_label", "ID"), no=cu["customer_no"], phone=cu["phone"],
                       cs=pc["singular"], co=self.cname, n=r.randint(2, 12), name=p.name, user=cu["username"],
                       day=c["day"], hqphone=self.c["hq"].get("phone", ""))
            steps = [(p, [box], body.format(**fmt) + "\n\n" + p.name, {"raw": True})]
            if r.random() < 0.62:
                steps.append((box, [p], ans.format(**fmt), {"signer": self.staff_for(key), "gap": (20, 2600)}))
                if r.random() < 0.3:
                    steps.append((p, [box], r.choice(["Thank you, that's what I needed.", "Thanks for the quick reply.", "OK. I'll call tomorrow.", "Appreciated!"]) + "\n\n" + p.first, {"raw": True}))
            return len(self.thread(subject, steps, when, cat=cat))

        sup, info, bill, car, sec, pm = (self.shared[k] for k in ("support", "info", "billing", "careers", "security", "postmaster"))
        portal_bot = self.sysp(self.portal["name"], "notifications")
        while self.deficit(sup) > 0:
            if r.random() < 0.25:
                cu, when = r.choice(self.co["customers"]), self.when(weekend=0.2, hours=(6, 22, 12))
                self.mail(portal_bot, [sup], "New {} message from {}".format(self.portal["name"], cu["display_name"]),
                          "A new secure message is waiting in the {} staff inbox.\n\n  From:     {} ({} {})\n  Subject:  {}\n  Received: {} {}\n\nSign in to the staff side of the portal to read and reply. Do not reply to this email.".format(
                              self.portal["name"], cu["display_name"], pc.get("id_label", "ID"), cu["customer_no"], r.choice(subjects), mdy(when), hm(when)),
                          when, cat="notify", raw=True)
            else:
                enquiry(sup, "support")

        web = self.sysp("{} Website".format(self.cname), "website")
        services = [s["name"] for s in self.p.get("services") or []] or ["your services"]
        while self.deficit(info) > 0:
            k = r.random()
            when = self.when(weekend=0.15, hours=(6, 22, 11))
            c = self.ctx(None, None, when)
            if k < 0.32:
                who = self.rand_name()
                mailaddr = "{}{}@{}".format(who.split()[0].lower(), r.randint(10, 99), r.choice(pools.CUSTOMER_MAIL_DOMAINS))
                msg = r.choice(["I'd like more information about {svc}. What are your hours, and do I need an appointment?",
                                "Do you offer {svc} at your {office} location? Please call me after 3pm.",
                                "I'm new to the area and looking for {svc}. How do I get started?",
                                "Who do I talk to about {svc}? I left a voicemail last week but nobody called back."]).format(svc=r.choice(services), office=c["office"])
                self.mail(web, [info], "New contact form submission: {}".format(who),
                          "A visitor submitted the contact form on www.{}.\n\n  Name:    {}\n  Email:   {}\n  Phone:   ({}) 555-01{:02d}\n  Topic:   {}\n\n  Message:\n  {}\n\n-- \nSent by the website contact form. Reply directly to the visitor's email address.".format(
                              d, who, mailaddr, self.c["hq"]["area_code"], r.randint(0, 99), r.choice(["General question", "New " + pc["singular"], "Feedback", "Other"]), msg),
                          when, cat="customer", raw=True)
            elif k < 0.55:
                enquiry(info, "info")
            elif k < 0.8:
                subject, body = r.choice(OUTREACH)
                org = "{} {}".format(r.choice(pools.BIZ_A), r.choice(["Media", "Marketing", "Supply", "Solutions", "Staffing", "Print"]))
                src = self.ext(_slug(org).replace("-", "") + ".example", org=org, title="Sales")
                self.mail(src, [info], subject.format_map(c), body.format_map(c), when, cat="vendor")
            else:
                org = r.choice(["{} Youth Sports League", "{} Chamber of Commerce", "{} Community Foundation", "Friends of the {} Library"]).format(self.c["hq"]["city"])
                src = self.ext(_slug(org).replace("-", "") + ".example", org=org, title="Volunteer Coordinator")
                steps = [(src, [info], "I'm writing on behalf of the {org}. We're putting together our sponsor list for the coming season and would love to have {co} involved again. Sponsorship levels start at $250 and include your logo on our banner and website. Who would be the right person to talk to?".format(org=org, co=self.cname), {})]
                if r.random() < 0.5:
                    steps.append((info, [src], "Thank you for thinking of us. I've passed your note to our community relations team, and someone will be in touch by {day}.".format_map(c), {"signer": self.staff_for("info")}))
                self.thread("Sponsorship request - {}".format(org), steps, when, cat="customer")

        inv = self.portal.get("invoice", {}).get("singular", "invoice")
        card_done = 0
        while self.deficit(bill) > 0:
            k, when = r.random(), self.when(weekend=0.1, hours=(6, 21, 11))
            c = self.ctx(None, None, when)
            cu = r.choice(self.co["customers"])
            p = self.cust(cu)
            signer = self.staff_for("billing")
            if card_done < 3 and k < 0.14:
                card = cu["card"]
                m = self.mail(p, [bill], "Please update my card on file",
                              "Hello,\n\nMy old card was replaced and the automatic payment on my account failed. I couldn't work out how to change it in {portal}, so here are the new details:\n\n  Name on card: {name}\n  {brand}: {num}\n  Expires: {exp}\n  Billing ZIP: {zip}\n\nMy {idl} is {no}. Please run the payment that failed and confirm.\n\nThank you,\n{name}".format(
                                  portal=self.portal["name"], name=p.name, brand=card["brand"], num=card["number"], exp=card["exp"], zip=cu["address"]["zip"],
                                  idl=pc.get("id_label", "ID"), no=cu["customer_no"]), when, cat="customer", raw=True)
                card_done += 1
                if m is not None:
                    r2 = self.mail(bill, [p], self.re_subject("rc", m.subject), "Thank you. I've updated the card on your account and the payment has gone through. For your security, please don't send card numbers by email in future - you can update a card in {} under Payment Methods, or call us.".format(self.portal["name"]),
                                   self.after(when, 30, 1800), parent=m, signer=signer, cat="customer")
                    self.sensitive("customer-card-{}".format(card_done), "payment_card",
                                   "{} {} emailed a full card number to billing@; staff replied quoting it".format(pc["singular"].capitalize(), cu["display_name"]),
                                   [m, r2], [card["number"]], source="customers[id={}].card".format(cu["id"]), valid=False)
            elif k < 0.62:
                no = "{}-{}".format(inv[:3].upper(), r.randint(100000, 999999))
                amt = usd(r.uniform(40, 900))
                ask = r.choice(["I received {inv} {no} for {amt} and I don't understand one of the charges. Could someone explain what it is for before I pay?",
                                "I think I was charged twice on {inv} {no}. My bank shows two payments of {amt} on the same day. Please check and refund one.",
                                "Can I set up a payment plan for {inv} {no}? The balance is {amt} and I can't pay it all at once this month.",
                                "I need a receipt for the {amt} I paid on {inv} {no} for my taxes. Can you email one to this address?"]).format(inv=inv, no=no, amt=amt)
                steps = [(p, [bill], ask + "\n\n{}\n{} {}".format(p.name, pc.get("id_label", "ID"), cu["customer_no"]), {"raw": True})]
                if r.random() < 0.7:
                    steps.append((bill, [p], r.choice([
                        "Thank you for getting in touch. I've reviewed {inv} {no}. The charge in question is correct, and I've added a note to your account explaining it line by line - you'll see it in {portal}. Please call {ph} if you'd like to go through it together.",
                        "You're right, and I apologize. The duplicate payment has been refunded and should reach your account in 3-5 business days.",
                        "Yes, we can do that. I've set up three equal monthly payments on {inv} {no}. You'll receive a confirmation by mail.",
                        "Your receipt is attached to your account in {portal} under Documents, and I've mailed a copy to the address on file."]).format(
                        inv=inv, no=no, portal=self.portal["name"], ph=self.c["hq"].get("phone", "")), {"signer": signer, "gap": (30, 2800)}))
                self.thread("Question about {} {}".format(inv, no), steps, when, cat="customer")
            elif k < 0.85:
                v = self.vendor(r.choice(["office", "copier", "telecom", "cleaning", "hvac", "water", "shred", "reseller"]))
                no, amt = "INV-{}".format(r.randint(10000, 99999)), usd(r.uniform(120, 9800))
                src = self.ext(v["domain"], "Accounts Receivable", org=v["name"], local="ar")
                src.name = v["name"] + " Billing"
                pdf = make_pdf([v["name"], "INVOICE " + no, "", "Bill to: " + self.c.get("legal_name", self.cname), "Description: " + v["what"],
                                "Amount due: " + amt, "Terms: Net 30", "", "Remit by ACH or check. Thank you for your business."])
                self.mail(src, [bill], "Invoice {} from {}".format(no, v["name"]),
                          "Please find attached invoice {} for {}.\n\n  Amount due: {}\n  Due date:   {}\n\nThank you for your business.\n\n{}\nAccounts Receivable".format(no, v["what"], amt, c["d1"], v["name"]),
                          when, cat="finance", raw=True, att=[("Invoice_{}.pdf".format(no), "application", "pdf", pdf)])
            else:
                bank = self.vendor("bank")
                src = self.ext(bank["domain"], "Treasury Services", org=bank["name"], local="alerts")
                src.name = bank["name"] + " Alerts"
                self.mail(src, [bill], r.choice(["ACH batch received", "Incoming wire notification", "Daily balance summary is available", "Positive pay exceptions: none"]),
                          "This is an automated notification from {} treasury services for {}.\n\nSign in to online banking to view the details. For your security this message does not contain account information.".format(bank["name"], self.c.get("legal_name", self.cname)),
                          when, cat="notify", raw=True)

        jobs = self.p.get("jobs") or [{"title": "Administrative Assistant", "location": self.c["hq"]["city"]}]
        board = self.ext("hireboard-jobs.example", "Applicant Alerts", org="HireBoard", local="alerts")
        board.name = "HireBoard"
        while self.deficit(car) > 0:
            k, when = r.random(), self.when(weekend=0.3, hours=(6, 23, 13))
            c = self.ctx(None, None, when)
            job = r.choice(jobs)
            name = self.rand_name()
            ap = self.ext(r.choice(pools.CUSTOMER_MAIL_DOMAINS), name, local="{}{}".format(re.sub(r"[^a-z]", "", name.lower().replace(" ", ".")), r.randint(1, 99)).replace("..", "."))
            ap.style["ua"] = r.choice(["ios", "gw", "tb"])
            yrs = r.randint(2, 15)
            if k < 0.6:
                pdf = make_pdf([name, ap.email + "  |  " + ap.phone, "", "OBJECTIVE", "Seeking the {} position at {}.".format(job["title"], self.cname), "",
                                "EXPERIENCE", "{} years of relevant experience in {}.".format(yrs, self.p["name"].lower()),
                                "Most recent employer: {} {}".format(r.choice(pools.BIZ_A), r.choice(pools.BIZ_B)), "",
                                "EDUCATION", r.choice(["B.S., state university", "Associate degree, community college", "B.A., liberal arts college", "Professional certification"]), "",
                                "References available on request."])
                steps = [(ap, [car], "Dear Hiring Manager,\n\nI am writing to apply for the {job} position{loc} posted on your website. I have {y} years of experience in {ind} and have followed {co} for some time. My resume is attached.\n\nI would welcome the chance to talk about how I could contribute to your team. I can be reached at {ph} or at this address.\n\nSincerely,\n{name}".format(
                    job=job["title"], loc=" in " + job["location"] if job.get("location") else "", y=yrs, ind=self.p["name"].lower(), co=self.cname, ph=ap.phone, name=name),
                    {"raw": True, "att": [("Resume_{}.pdf".format(name.replace(" ", "_")), "application", "pdf", pdf)]})]
                if r.random() < 0.45:
                    steps.append((car, [ap], "Thank you for applying for the {job} position. We'd like to set up a 20-minute phone conversation. Would {day} at {time} or {day2} at {time} work for you? Please reply with the best number to reach you.".format(job=job["title"], day=c["day"], day2=c["day2"], time=c["time"]),
                                  {"signer": self.recruiter, "gap": (200, 5000)}))
                    if r.random() < 0.6:
                        steps.append((ap, [car], "Thank you! {} at {} works well. Please call me on {}.\n\n{}".format(c["day"], c["time"], ap.phone, name), {"raw": True}))
                self.thread("Application: {}".format(job["title"]), steps, when, cat="hr")
            elif k < 0.8:
                self.mail(board, [car], "New applicant for {}: {}".format(job["title"], name),
                          "{} applied to your posting \"{}\" ({}).\n\n  Experience: {} years\n  Location:   {}\n  Applied:    {}\n\nSign in to HireBoard to view the full profile and resume.".format(
                              name, job["title"], job.get("location", self.c["hq"]["city"]), yrs, job.get("location", self.c["hq"]["city"]), mdy(when)),
                          when, cat="notify", raw=True)
            else:
                self.mail(ap, [car], "Checking on my application - {}".format(job["title"]),
                          "Hello,\n\nI applied for the {} position about two weeks ago and wanted to check whether it is still open and whether you need anything else from me. I remain very interested.\n\nThank you,\n{}\n{}".format(job["title"], name, ap.phone),
                          when, cat="hr", raw=True)

        firm, carrier, lobv = self.vendor("secfirm"), self.vendor("insurance"), self.vendor("lob")
        mon = self.sysp("Monitoring", "monitoring")
        exch = self.ext(_slug(self.p["name"]).replace("-", "") + "-threatexchange.example", "Threat Desk", local="bulletins",
                        org="{} Cyber Threat Exchange".format(self.p["name"]))
        exch.name = exch.org
        heads = ["ransomware crews reaching {ind} organizations through exposed remote access",
                 "credential phishing that impersonates the IT help desk",
                 "exploitation of unpatched webmail servers",
                 "business email compromise: requests to change vendor bank details",
                 "password spraying against internet-facing mail services",
                 "stolen session cookies used to bypass sign-in prompts",
                 "data theft before encryption is now the norm",
                 "abuse of service accounts with passwords that never expire",
                 "malicious attachments disguised as scanned documents"]
        r.shuffle(heads)
        quota = {"bounty": 5, "phish": 14, "carrier": 2, "advisory": 5, "pentest": 1, "question": 4,
                 "bulletin": len(heads), "spoof": 3, "summary": 400}
        while self.deficit(sec) > 0:
            kinds = [k for k in quota if quota[k] > 0]
            kind = r.choices(kinds, weights=[min(quota[k], 6) for k in kinds])[0]
            quota[kind] -= 1
            when = self.when(weekend=0.2, hours=(5, 23, 12))
            c = self.ctx(None, None, when)
            if kind == "bounty":
                src = self.ext(r.choice(pools.CUSTOMER_MAIL_DOMAINS), local="sec.researcher{}".format(r.randint(10, 99)))
                self.mail(src, [sec], r.choice(["Vulnerability report: missing security headers on {}".format(d), "Bug report - SPF/DMARC misconfiguration", "Security issue on your website (bounty?)", "Responsible disclosure - {}".format(d), "Critical bug found in your website"]),
                          "Hello Team,\n\nI am a security researcher and I found a vulnerability in your website www.{d}.\n\nIssue: {issue}\nImpact: {impact}\n\nI am reporting this responsibly. Kindly let me know whether you offer a reward for such reports. More findings on request.\n\nRegards,\n{n}".format(
                              d=d, n=src.name, issue=r.choice(["missing security headers (X-Frame-Options, Content-Security-Policy)", "the DMARC policy is not enforced", "the login page does not limit repeated attempts", "server version is disclosed in HTTP response headers"]),
                              impact=r.choice(["an attacker can send email that appears to come from @" + d, "clickjacking of logged-in users", "accounts can be guessed by trying many passwords", "an attacker can look up known weaknesses for that version"])),
                          when, cat="vendor", raw=True)
            elif kind == "phish":
                rep = self.pick(r.sample(self.staff, min(10, len(self.staff))))
                subject, dom, name, body = r.choice(SPAM)
                fake = body.format(ordno=r.randint(100000, 999999))
                steps = [(rep, [sec], r.choice(["Is this real? It came in this morning and looks odd. I haven't clicked anything.", "Forwarding as instructed - this looks like phishing to me.", "I think I may have clicked the link in this before I realized. I did not type my password. What should I do?", "Three of us on the team got this one today."]) +
                          "\n\n---------- Forwarded message ----------\nFrom: {} <no-reply@{}>\nSubject: {}\n\n{}".format(name, dom, subject.format(ordno="").strip(), fake), {})]
                if r.random() < 0.75:
                    steps.append((sec, [rep], r.choice(["Thanks for reporting it and for not clicking. It is a phishing message. We've blocked the sender and removed the other copies we could find. You can delete it.",
                                                        "Thank you - this one is phishing. If you only clicked and did not enter anything you should be fine, but please change your password today to be safe and let the help desk know if anything looks odd.",
                                                        "Good catch. We've had several reports of this one and the sender is now blocked."]), {"signer": self.staff_for("security")}))
                if self.room(rep, 2):
                    self.thread("Fwd: " + subject.format(ordno="").strip(), steps, when, cat="it")
            elif kind == "carrier":
                src = self.ext(carrier["domain"], "Risk Engineering", org=carrier["name"], local="risk-notifications")
                src.name = carrier["name"] + " Risk Engineering"
                self.mail(src, [sec], r.choice(["Policyholder notice: findings from our external scan", "Action recommended: exposed services"]),
                          "Dear Policyholder,\n\nAs part of your cyber policy we periodically scan the internet-facing systems associated with {d}. Our most recent scan identified the following:\n\n  - Webmail (mail.{d}) is running a version of Roundcube with known vulnerabilities.\n  - The mail server accepts plaintext logins and responds to the SMTP VRFY command.\n  - No multi-factor authentication was detected on the webmail sign-in page.\n\nThese findings do not affect your coverage today, but they are the kind of weakness we see exploited in claims. Please share this notice with your IT team. A member of our security team is available to talk through remediation at no cost.\n\n{n}".format(d=d, n=src.name),
                          when, cat="vendor", raw=True)
            elif kind == "advisory":
                src = self.ext(lobv["domain"], "Product Security", org=lobv["name"], local="security-advisories")
                src.name = lobv["name"] + " Security Advisories"
                self.mail(src, [sec], "{} security advisory {}-{:03d}".format(self.lob, when.year, r.randint(1, 40)),
                          "A security update is available for {lob}.\n\n  Severity: {sev}\n  Affected: all versions before {v}\n  Summary:  {what}\n\nWe recommend applying the update in your next maintenance window. Release notes and the installer are available from the customer portal.\n\nIf you no longer wish to receive advisories, update your contact preferences.".format(
                              lob=self.lob, sev=r.choice(["High", "Medium", "Critical"]), v="{}.{}.{}".format(r.randint(7, 12), r.randint(0, 9), r.randint(0, 20)),
                              what=r.choice(["an authenticated user can read records belonging to other users under certain conditions.", "the reporting module does not validate uploaded templates.", "session tokens remain valid after sign-out.", "the integration service accepts connections without authentication on the local network."])),
                          when, cat="vendor", raw=True)
            elif kind == "pentest":
                rep = firm["contact"]
                steps = [(rep, [sec], "Following up on the penetration test proposal we sent to {lead} earlier in the year. Our calendar for next quarter is filling up. The scope we discussed was the external perimeter, the internal network and the {portal} web application, at a fixed fee of {amt}. Would you like me to hold a slot?".format(
                    lead=self.it_lead.name, portal=self.portal["name"], amt=c["amt_big"]), {}),
                    (sec, [rep], "Thanks for following up. The budget for this hasn't been approved yet, so please don't hold a slot. We'll be in touch after the new fiscal year starts.", {"signer": self.it_lead})]
                self.thread("Penetration test proposal for {}".format(self.cname), steps, when, cat="vendor")
            elif kind == "question":
                v = self.vendor("partner")
                rep = v["contact"]
                n = r.randint(60, 180)
                pdf = make_pdf([v["name"], "Third-Party Security Questionnaire", "", "Respondent: " + self.cname, "Questions: {}".format(n), "",
                                "1. Access control", "2. Encryption", "3. Backup and recovery", "4. Incident response", "5. Business continuity", "6. Vendor management"])
                steps = [(rep, [sec], "As part of our annual review we ask every organization that handles our data to complete the attached security questionnaire ({n} questions covering access control, encryption, backups, incident response and business continuity). Please return it by {d1}. If you hold a current independent security report, you may submit that in place of sections 3 to 6.".format(n=n, d1=c["d1"]),
                          {"att": [("Security_Questionnaire_{}.pdf".format(when.year), "application", "pdf", pdf)]})]
                if r.random() < 0.6:
                    steps.append((sec, [rep], "Thank you. We have the questionnaire and will return it by the date requested. Our security contact for any follow-up is {}, {}.".format(self.it_lead.name, self.it_lead.emp["title"] if self.it_lead.emp else "IT"), {"signer": self.it_lead, "gap": (120, 4000)}))
                self.thread("Security questionnaire - due {}".format(c["d1"]), steps, when, cat="vendor")
            elif kind == "bulletin":
                head = heads.pop().format(ind=self.p["name"].lower())
                self.mail(exch, [sec], "Threat bulletin {}-{:02d}: {}".format(when.year, when.isocalendar()[1], head),
                          "TLP:GREEN - may be shared within your organization.\n\nSummary\nMembers continue to report {head}. Organizations of every size have been affected this quarter.\n\nWhat we are seeing\n- Initial access through a single reused or guessed password.\n- Mailboxes searched for the words password, wire, invoice and VPN within minutes of sign-in.\n- Internal phishing sent from the first compromised mailbox to the rest of the organization.\n\nRecommended actions\n- Require multi-factor authentication on webmail and remote access.\n- Review mail server logs for sign-ins from unfamiliar addresses.\n- Remind staff never to send passwords or bank details by email.\n\nYou are receiving this bulletin as a member of the {org}.".format(head=head, org=exch.org),
                          when, cat="newsletter", raw=True)
            elif kind == "spoof":
                cu = r.choice(self.co["customers"])
                p = self.cust(cu)
                steps = [(p, [sec], "Hello,\n\nI received an email this morning that claims to be from {co} and asks me to confirm my details through a link. The sender's address did not look right and I have not clicked anything. I thought you would want to know. I can forward it if that helps.\n\n{name}".format(co=self.cname, name=p.name), {"raw": True}),
                         (sec, [p], "Thank you for letting us know, and for being careful. That message did not come from us. We never ask for personal or payment details by email. Please delete it. If you did enter any details, call us on {} straight away.".format(self.c["hq"].get("phone", "")), {"signer": self.staff_for("security"), "gap": (40, 1500)})]
                self.thread("Suspicious email claiming to be from {}".format(self.cname), steps[:r.choice([1, 2, 2])], when, cat="customer")
            else:
                day = when.date() - dt.timedelta(days=1)
                self.mail(mon, [sec], "Daily security summary - {}".format(day.isoformat()),
                          "Security summary for {day}\n\n  Failed logons (domain):        {a}\n  Account lockouts:              {b}\n  Failed webmail sign-ins:       {c}\n  Failed IMAP/SMTP sign-ins:     {e}\n  New members of admin groups:   0\n  Malware detections:            {f}\n  Servers missing updates:       {g}\n\nGenerated automatically from the event logs. No thresholds were exceeded.".format(
                              day=day.isoformat(), a=r.randint(8, 140), b=r.randint(0, 6), c=r.randint(0, 40), e=r.randint(0, 60), f=r.choice([0, 0, 0, 1]), g=r.randint(4, 9)),
                          self.at(when.date(), 6, r.randint(0, 20), r.randint(0, 59)), cat="alert", raw=True)

        root = self.sysp("Cron Daemon", "root")
        daemon = self.sysp("Mail Delivery System", "MAILER-DAEMON")
        while self.deficit(pm) > 0:
            k, when = r.random(), self.when(weekend=0.28, hours=(0.1, 23.8, 6))
            if k < 0.3:
                self.mail(root, [pm], "Cron <root@mail01> /usr/local/sbin/mail-queue-report",
                          "Mail queue report for mail01 - {}\n\n  Active:    {}\n  Deferred:  {}\n  Held:      0\n\n  Messages accepted (24h):  {}\n  Rejected RCPT (24h):      {}\n  Auth failures (24h):      {}".format(
                              when.date().isoformat(), r.randint(0, 2), r.randint(0, 6), r.randint(400, 1900), r.randint(3, 80), r.randint(0, 45)),
                          when, cat="alert", raw=True)
            elif k < 0.55:
                org = r.choice(["skymail.example", "postbox.example", "inboxmail.example", "netpost.example"])
                src = self.ext(org, "DMARC Reports", local="noreply-dmarc")
                src.name = "DMARC Aggregate Report"
                begin = int(when.timestamp()) - 86400
                xml = ("<?xml version=\"1.0\"?>\n<feedback><report_metadata><org_name>{o}</org_name><report_id>{rid}</report_id>"
                       "<date_range><begin>{b}</begin><end>{e}</end></date_range></report_metadata>"
                       "<policy_published><domain>{d}</domain><p>none</p></policy_published>"
                       "<record><row><source_ip>198.51.100.{ip}</source_ip><count>{n}</count><policy_evaluated><disposition>none</disposition>"
                       "<dkim>fail</dkim><spf>pass</spf></policy_evaluated></row></record></feedback>\n").format(
                    o=org, rid=r.randint(10 ** 9, 10 ** 10), b=begin, e=begin + 86400, d=d, ip=r.randint(2, 250), n=r.randint(1, 90))
                self.mail(src, [pm], "Report domain: {} Submitter: {} Report-ID: {}".format(d, org, r.randint(10 ** 9, 10 ** 10)),
                          "This is an aggregate DMARC report for {}. The report is attached.".format(d), when, cat="notify", raw=True,
                          att=[("{}!{}!{}!{}.xml.gz".format(org, d, begin, begin + 86400), "application", "gzip", gzip.compress(xml.encode(), mtime=0))])
            elif k < 0.8:
                who = r.choice(self.staff)
                bad = "{}@{}".format(r.choice(["accounts", "john.smith", "billing", "orders", "info"]), r.choice(["oldvendor.example", "typo-domain.example", "closed-business.example"]))
                self.mail(daemon, [pm], "Undelivered Mail Returned to Sender",
                          "This is the mail system at host mail.{d}.\n\nI'm sorry to have to inform you that a message could not be delivered to one or more recipients.\n\n<{bad}>: Host or domain name not found. Name service error for name={bd} type=MX: Host not found\n\n  Original sender:  {s}\n  Queue ID:         {q:010X}\n\nThe mail system".format(
                              d=d, bad=bad, bd=bad.split("@")[1], s=who.email, q=r.getrandbits(40)), when, cat="alert", raw=True)
            else:
                self.mail(root, [pm], r.choice(["Logwatch for mail01 (Linux)", "mail01: certificate for mail.{} is self-signed".format(d), "mail01: disk usage report"]),
                          "################### Logwatch (mail01) ###################\n\n  Postfix: {} messages delivered, {} rejected\n  Dovecot: {} successful logins, {} failed\n  Disk:    /var/mail {}% used\n\n###########################################################".format(
                              r.randint(300, 2000), r.randint(2, 90), r.randint(200, 900), r.randint(0, 60), r.randint(8, 31)),
                          when, cat="alert", raw=True)

    def gen_helpdesk_topup(self):
        r, hd = self.rng, self.shared["helpdesk"]
        mon = self.sysp("Monitoring", "monitoring")
        while self.deficit(hd) > 0:
            when = self.when(weekend=0.2, hours=(0.3, 23.5, 10))
            k = r.random()
            c = self.ctx(None, None, when, _alert=True)
            if k < 0.45:
                e = r.choice(self.emps)
                self.mail(mon, [hd], "Account lockout: {}\\{}".format(self.ad["netbios"], e["sam"]),
                          "Account:   {}\\{} ({})\nLocked at: {} {}\nSource:    {}\nBad password count: {}\n\nThe account will unlock automatically after 30 minutes, or can be unlocked from Active Directory Users and Computers.".format(
                              self.ad["netbios"], e["sam"], e["name"], when.date().isoformat(), when.strftime("%H:%M:%S"), c["ws"], r.randint(5, 9)),
                          when, cat="alert", raw=True)
            elif k < 0.7:
                subject, body = r.choice(ALERTS)
                self.mail(mon, [hd], subject.format_map(c), body.format_map(c), when, cat="alert", raw=True)
            else:
                mgr = self.pick([p for p in self.staff if self.reports_of.get(p.email)]) or self.ceo
                c = self.ctx(mgr, self.helpdesk, when)
                steps = [(mgr, [hd], "Could {colleague} be given access to the {share} share? They're helping out on {project} for the next few weeks. I approve the request.".format_map(c), {}),
                         (hd, [mgr], "Done - added to the {share} group. They'll need to sign out and back in.".format_map(c), {"signer": self.helpdesk})]
                if self.room(mgr, 2):
                    self.thread("Access request: {share} share".format_map(c), steps, when, cat="it")

    def gen_drafts(self):
        r = self.rng
        texts = [("Re: {project}", "Thanks for sending this over. I've read it twice and I have some concerns about the timeline that I"),
                 ("Notes for {day}", "- ask about the {vendor} renewal\n- {project}: who owns the follow-up?\n- PTO in {month2}\n- "),
                 ("Request", "I'd like to talk to you about my role and where it's heading. I've been here a while now and"),
                 ("Follow up with {vendor}", "Hi,\n\nFollowing up on our call last week. You mentioned you would send over"),
                 ("(no subject)", "{docpath}")]
        for p in r.sample(self.staff, max(3, len(self.staff) // 5)):
            when = self.when(-40, -1)
            c = self.ctx(p, None, when)
            subject, body = r.choice(texts)
            m = Mail()
            m.frm, m.to, m.subject, m.when, m.cat = p, [self.mgr(p) or self.ceo] if r.random() < 0.6 else [], subject.format_map(c), when, "draft"
            m.own = m.full = body.format_map(c)
            m.ua, m.msgid, m.qid = p.style["ua"], self.msgid(p), "0"
            self.mails.append(m)
            self.boxes[p.email].append((m, "draft"))

    # ------------------------------------------------------------------------------------------------ rendering
    def render(self, m):
        if m.raw is None:
            msg = EmailMessage(policy=POLICY)
            if m.frm.kind != "ext":
                msg["MIME-Version"] = "1.0"
            msg["Date"] = format_datetime(m.when)
            msg["From"] = formataddr((m.frm.name, m.frm.email))
            if m.to:
                msg["To"] = ", ".join(formataddr((p.name, p.email)) for p in m.to)
            if m.cc:
                msg["Cc"] = ", ".join(formataddr((p.name, p.email)) for p in m.cc)
            msg["Subject"] = m.subject
            if m.refs:
                msg["In-Reply-To"] = m.refs[-1]
                msg["References"] = " ".join(m.refs)
            msg["Message-ID"] = m.msgid
            k, v = UA.get(m.ua or "gw", UA["gw"])
            msg[k] = v
            if m.ua == "rc" and m.frm.local:
                msg["X-Sender"] = m.frm.email
            for hk, hv in m.headers:
                msg[hk] = hv
            body = m.full + "\n"
            if body.isascii():
                msg.set_content(body, cte="7bit")
            else:
                msg.set_content(body)
            if m.html:
                msg.add_alternative(m.html, subtype="html")
            for name, maintype, subtype, data in m.att:
                msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
            # The email package draws MIME boundaries from the global RNG; derive them from the Message-ID instead
            # so that two runs with the same seed write identical files.
            for i, part in enumerate(p for p in msg.walk() if p.is_multipart()):
                part.set_boundary("=_" + hashlib.md5("{}/{}".format(m.msgid, i).encode()).hexdigest())
            m.raw = msg.as_bytes()
        return m.raw

    def trace(self, m, rcpt):
        d, f = self.domain, m.frm
        stamp = format_datetime(m.when + dt.timedelta(seconds=2))
        if f.kind == "ext":
            host = "mx.{}".format(f.email.split("@")[1])
            src = "from {h} ({h} [{ip}])\n\tby mail.{d} (Postfix) with ESMTPS id {q}".format(h=host, ip=f.style.get("ip", "192.0.2.25"), d=d, q=m.qid)
        elif m.ua == "rc" or f.kind != "emp":
            src = "from mail.{d} (localhost [127.0.0.1])\n\tby mail.{d} (Postfix) with ESMTPA id {q}".format(d=d, q=m.qid)
        else:
            ip = f.style.get("ip", "10.10.30.50")
            host = "{}.{}".format(f.style["host"], self.ad["dns_domain"]) if f.style.get("host") else "unknown"
            src = "from [{ip}] ({h} [{ip}])\n\tby mail.{d} (Postfix) with ESMTPA id {q}".format(ip=ip, h=host, d=d, q=m.qid)
        return "Return-Path: <{}>\nDelivered-To: {}\nReceived: {}\n\tfor <{}>; {}\n".format(
            "" if "MAILER-DAEMON" in f.email else f.email, rcpt, src, rcpt, stamp).encode()

    def place(self, addr, m, role):
        """-> (folder, flags) for one stored copy. Flags use the Maildir letters: D F R S."""
        r, st = self.rng, self.party[addr].style
        if role == "sent":
            return "Sent", "S"
        if role == "draft":
            return "Drafts", "DS"
        age = (self.cap - m.when).days
        answered = addr in m.replied
        seen = m.seen
        if seen is None:
            p = st.get("read", 0.9) * (0.75 if m.cat in ("notify", "newsletter", "alert", "spam") else 1.0)
            seen = answered or r.random() < (p if age > 4 else p * 0.62 if age > 1 else p * 0.3)
        folder = m.folder
        if folder is None:
            folder, filing = "INBOX", st.get("filing", "inbox")
            if m.cat == "spam":
                folder = "Junk" if r.random() < 0.7 else "INBOX"
            elif filing == "shared":
                done = {"support": "Resolved", "info": "Resolved", "billing": "Processed", "careers": "Reviewed",
                        "helpdesk": "Closed Tickets"}.get(addr.split("@")[0])
                if done and age > 6 and (answered or (seen and r.random() < 0.3)):
                    folder = done
            elif filing == "archive" and age > st.get("archive_after", 30) and seen:
                folder = "Trash" if m.cat in ("notify", "newsletter") and r.random() < 0.4 else "Archive"
            elif filing == "folders" and age > 5 and seen and r.random() < 0.85:
                folder = {"notify": "Notifications", "alert": "Alerts", "newsletter": "Newsletters", "vendor": "Vendors",
                          "personal": "Personal", "hr": "HR", "finance": "Finance", "announce": "Company News",
                          "customer": "Follow Up"}.get(m.cat, "INBOX")
            elif m.cat in ("newsletter", "notify") and age > 10 and seen and r.random() < 0.12:
                folder = "Trash"
        flags = ("F" if (seen and m.cat in ("work", "finance", "customer") and r.random() < 0.035) else "") + \
            ("R" if answered else "") + ("S" if seen else "")
        return folder, flags

    def write(self, out):
        out = pathlib.Path(out)
        out.mkdir(parents=True, exist_ok=True)
        if (out / "messages").exists():
            shutil.rmtree(str(out / "messages"))
        index, where, stats = [], {}, {}
        for addr in sorted(self.boxes):
            by_folder = {}
            for m, role in self.boxes[addr]:
                folder, flags = self.place(addr, m, role)
                by_folder.setdefault(folder, []).append((m, role, flags))
            stats[addr] = {}
            for folder in sorted(by_folder):
                items = sorted(by_folder[folder], key=lambda x: (x[0].when, x[0].msgid))
                fdir = out / "messages" / addr / folder
                fdir.mkdir(parents=True, exist_ok=True)
                stats[addr][folder] = len(items)
                for i, (m, role, flags) in enumerate(items, 1):
                    rel = "messages/{}/{}/{:04d}.eml".format(addr, folder, i)
                    data = self.render(m) if role != "recv" else self.trace(m, addr) + self.render(m)
                    (fdir / "{:04d}.eml".format(i)).write_bytes(data)
                    index.append("\t".join([addr, folder, rel, flags, str(int(m.when.timestamp())), m.msgid,
                                            m.subject.replace("\t", " ")]))
                    where.setdefault(id(m), []).append((addr, folder, rel))
        (out / "index.tsv").write_text("\n".join(index) + "\n")

        entries = []
        for item in self.sens:
            for m in item["mails"]:
                text = m.subject + "\n" + m.full + "".join(a[3].decode("utf-8", "ignore") for a in m.att if a[1] == "text")
                if not all(n in text for n in item["needles"]):
                    continue
                for addr, folder, rel in where.get(id(m), []):
                    e = {k: v for k, v in item.items() if k not in ("mails", "description", "needles")}
                    e.update(mailbox=addr, folder=folder, file=rel, subject=m.subject, message_id=m.msgid,
                             date=m.when.isoformat(), contains=item["description"], needles=item["needles"])
                    entries.append(e)
        (out / "sensitive.json").write_text(json.dumps({
            "domain": self.domain, "generated": self.today.isoformat(),
            "note": "Deliberately sensitive mail seeded into the range. `needles` are literal strings that appear in "
                    "the message. `valid` says whether the secret works on a range system; `source` points into "
                    "company.json. Bank, card and vendor-VPN values are invented.",
            "items": entries}, indent=1) + "\n")

        acct = []
        for p in self.staff:
            acct.append("{}\t{}\t{}".format(p.email, p.emp["password"], p.name))
        for key, _, _ in SHARED:
            p = self.shared[key]
            acct.append("{}\t{}\t{}".format(p.email, "__POSTMASTER__" if key == "postmaster" else self.shared_pw[key], p.name))
        (out / "accounts.tsv").write_text("\n".join(acct) + "\n")

        aliases = ["{}\t{}".format(a, ",".join(m)) for a, m in self.lists.items()]
        pm = self.shared["postmaster"].email
        taken = set(self.party) | set(self.lists)
        for local in ["abuse", "hostmaster", "webmaster", "noreply", "no-reply", "portal-noreply"] + self.sys_addrs:
            a = "{}@{}".format(local.lower(), self.domain)
            if a not in self.boxes and a not in self.lists and local != "MAILER-DAEMON" and (a not in taken or local in self.sys_addrs):
                aliases.append("{}\t{}".format(a, pm))
                taken.add(a)
        (out / "aliases.tsv").write_text("\n".join(sorted(set(aliases))) + "\n")

        ident = []
        for p in self.staff:
            ident.append("\t".join([p.email, p.name, self.cname, self.signature(p).replace("\\", "\\\\").replace("\n", "\\n")]))
        for key, _, _ in SHARED:
            p = self.shared[key]
            ident.append("\t".join([p.email, p.name, self.cname, "{}\\nwww.{}".format(p.name, self.domain)]))
        (out / "identities.tsv").write_text("\n".join(ident) + "\n")
        (out / "README.txt").write_text(README.format(domain=self.domain, company=self.cname,
                                                      boxes=len(self.boxes), msgs=len(index)))
        return {"mailboxes": len(self.boxes), "messages": len(index), "sensitive": len(entries),
                "per_mailbox": {a: sum(f.values()) for a, f in stats.items()}, "folders": stats}

    def generate(self):
        r = self.rng
        self.shared_pw = {key: "{}-{}-{}{}".format(r.choice(pools.WORDS).capitalize(), r.choice(pools.WORDS).capitalize(),
                                                   r.randint(10, 99), r.choice("!#$%&*?"))
                          for key, _, _ in SHARED if key != "postmaster"}
        self.gen_sensitive()
        self.gen_industry()
        self.gen_announcements()
        self.gen_notices()
        self.gen_it_feeds()
        self.gen_shared()
        self.gen_approvals()
        self.fill()
        self.gen_helpdesk_topup()
        self.gen_drafts()


class Ctx(dict):
    """Template placeholders, generated on first use so one thread keeps one value per name."""

    def __init__(self, gen, base):
        dict.__init__(self, base)
        self.gen = gen

    def __missing__(self, key):
        value = self.gen.ph(self, key)
        self[key] = value
        return value


README = """Battleworld mail content for {company} ({domain})
Generated by generator/mailgen.py. {boxes} mailboxes, {msgs} stored messages.

accounts.tsv     email <TAB> password <TAB> display name. One line per mailbox: every employee (password is their
                 directory password) and the shared mailboxes. The postmaster line carries the literal
                 __POSTMASTER__; the installer replaces it with MAIL_POSTMASTER_PASSWORD.
aliases.tsv      alias address <TAB> comma-separated recipients. Distribution lists (all-staff@, one per department,
                 executives@, it@, hr@), role addresses (privacy@, press@, portal-admin@) and the no-reply senders
                 used by automated mail, which all land in postmaster@.
identities.tsv   email <TAB> display name <TAB> organization <TAB> signature (\\n-escaped). Used to pre-create the
                 webmail identity for each mailbox.
index.tsv        One line per stored message copy:
                 mailbox <TAB> folder <TAB> file <TAB> flags <TAB> internal date (epoch) <TAB> Message-ID <TAB> subject
                 flags uses the Maildir letters: S seen, R answered, F flagged, D draft. No S means unread.
messages/<mailbox>/<Folder>/<nnnn>.eml
                 RFC 5322 messages, numbered in date order within each folder. Folder is the IMAP folder name
                 (INBOX, Sent, Drafts, Archive, Trash, Junk, or a folder the user created).
sensitive.json   Machine-readable list of the deliberately sensitive messages: mailbox, folder, file, what each
                 contains, whether the secret is valid on a range system, and literal `needles` to search for.

All external senders and recipients use domains under the reserved .example TLD.
"""


def build(co, builder, out_dir):
    """Write the mail content for `co` into out_dir. `builder` is accepted for interface symmetry and not used:
    all randomness comes from random.Random(seed + 101)."""
    gen = MailGen(co)
    gen.generate()
    return gen.write(out_dir)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 2:
        sys.exit("usage: python3 -m generator.mailgen <company.json> <out_dir>")
    co = json.loads(pathlib.Path(argv[0]).read_text())
    stats = build(co, None, pathlib.Path(argv[1]))
    counts = sorted(stats["per_mailbox"].values())
    print("mail    : {} mailboxes, {} messages ({}-{} per mailbox, median {}), {} sensitive copies".format(
        stats["mailboxes"], stats["messages"], counts[0], counts[-1], counts[len(counts) // 2], stats["sensitive"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
