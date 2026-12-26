# RST AI Copilot for Prometheus Enterprise Edition — Commercial License Agreement

Version 3.0 · Effective 2026-12-26

This version replaces the End User License Agreement 2.0 of 2026-11-24. A paid
License whose Subscription Term began under version 2.0 stays under version 2.0
until that term ends.

The core of RST AI Copilot for Prometheus is open source software licensed under the
GNU Affero General Public License, version 3 only (the "AGPL"), and published at
https://github.com/reallysec/RST-AI-Copilot-for-Prometheus. This Commercial License
Agreement (the "Agreement") governs the Enterprise Edition. It does not govern or
restrict your use of the open source core under the AGPL (see Section 2.3).

This Agreement is between Anhui Reallysec Information Technology Ltd.
("Reallysec") and the organization or individual that activates a License or
uses the Software with one ("you"). The administrator who activates a License is
asked to accept this Agreement first. By accepting it, or by using the Software
with a License, you agree to this Agreement. If you accept it on behalf of an
organization, you represent that you have the authority to bind that
organization, and "you" refers to that organization. If you do not agree, do not
activate a License.

If you use RST AI Copilot for Prometheus without a License, the AGPL governs your use
of the Open Source Core, and only Section 2.4 applies to the Enterprise Modules
that official images also contain.

**Please read the sections in bold with particular care. They limit Reallysec's
warranties, indemnity and liability (Sections 9, 10 and 11), restrict how you may
use the Software (Sections 3 and 14), and set out your responsibilities for Your
Data (Section 6), for AI Output, and for changes the Software makes in your
Prometheus and Alertmanager at your direction (Section 9.3).**

## 1. Definitions

- **"Software"** means the RST AI Copilot for Prometheus Enterprise Edition as
  delivered by Reallysec, including container images, the Open Source Core, the
  Enterprise Modules, deployment files, Documentation, Content Packs, and any
  updates Reallysec provides.
- **"Open Source Core"** means the source code of RST AI Copilot for Prometheus that
  Reallysec publishes under the AGPL, and object code built from it.
- **"Enterprise Modules"** means the software modules that Reallysec licenses only
  under this Agreement and not under the AGPL. They do not include third-party
  components.
- **"Enterprise Features"** means the features that the Software makes available
  only under a License.
- **"Documentation"** means the user and installation guides Reallysec publishes
  for the Software at https://reallysec.com/en/docs.
- **"License"** means the license key or license file issued by Reallysec that
  states your edition (Enterprise or trial), feature set, Node count, and term.
- **"Subscription Term"** means the term of a paid License stated in your License
  or Order.
- **"Node"** means one running installation of the Software with a License,
  identified by its installation identifier and host fingerprint.
- **"Order"** means the online order, quotation, purchase order, or other document
  under which you acquired the License.
- **"Your Data"** means the metrics, alerts, alert rules, silences, device and
  inventory records, queries, and other data that the Software reads from your
  Prometheus, Alertmanager and Grafana systems or otherwise processes on your
  behalf, and the records the Software stores.
- **"Language-Model Provider"** means the provider of a language-model endpoint
  configured in the Software, including a model you host yourself.
- **"AI Output"** means queries, analyses, summaries, answers, proposed alert
  rules, reports, and other content that the Software generates with a language
  model.
- **"Write Actions"** means changes the Software makes in your monitoring systems
  when you or your users instruct it to: writing, changing or removing alert rules
  in the rule files the Software manages and reloading Prometheus so they take
  effect (after approval where the Software requires it), and creating or expiring
  silences in Alertmanager.
- **"Content Pack"** means a file signed by Reallysec that delivers prompts,
  metric dictionaries, rule packs, runbooks, and similar content to the Software
  without a new release.

## 2. License Grant

### 2.1 Grant

Subject to this Agreement and payment of the applicable fees, Reallysec grants you
a non-exclusive, non-transferable, non-sublicensable license, for the term stated
in your License, to install and use the Software for your business operations, on
no more Nodes than your License permits and limited to the features your License
includes. There is no limit on the number of users. Your affiliates, employees,
and contractors may use the Software on your behalf; you are responsible for their
compliance with this Agreement.

You may run the Software on your own hardware or on infrastructure that you
control and that a cloud or hosting provider operates for you, provided the
provider does not use the Software for its own purposes.

If you provide managed network or monitoring services, your own personnel may use the Software
to deliver those services. Your customers may be given access to the Software only
if your Order says so.

### 2.2 Trials

A trial License grants the same rights for evaluation only, for the trial period
stated in the License.

### 2.3 Open Source Core

The Open Source Core included in the Software remains available to you under the
AGPL, and nothing in this Agreement limits the rights the AGPL gives you in it.
While you hold a paid License, you may instead use the Open Source Core under this
Agreement, as part of the Software and within the scope of this Section 2. The
AGPL's obligations then do not apply to that use, including where you modify the
Open Source Core for your own business operations. This does not change the terms
of third-party components (Section 5).

### 2.4 Enterprise Modules without a License

Official images contain the Enterprise Modules whether or not you have a License.
Without a License the Enterprise Features stay locked, and you may copy, store, and
run the Enterprise Modules for your own use, unmodified, with the Enterprise
Features locked, and only as part of an official image. Only this Section 2.4,
items 1 and 2 of Section 3, and Sections 4, 9.2, 11, 15, and 16 apply to those
modules, and nothing in this Agreement applies to your use of the Open Source Core.
If you want to run open source code only, build the software from its public
source.

## 3. Restrictions

**Except as the AGPL permits for the Open Source Core, you must not, and must not
permit any third party to:**

1. **bypass, disable, or tamper with the License checks or the mechanisms that
   keep Enterprise Features locked, or use an Enterprise Feature that your License
   does not cover;**
2. **modify, decrypt, decompile, disassemble, or reverse engineer the Enterprise
   Modules, except to the extent applicable law expressly permits despite this
   restriction;**
3. **offer the Software to third parties as a hosted or managed service, or
   otherwise give third parties access to it, except as Section 2.1 permits;**
4. **sell, rent, lease, lend, sublicense, distribute, or otherwise transfer the
   Software or the License, except as Reallysec agrees in writing;**
5. **use one License on more Nodes than it permits;**
6. **remove or obscure any copyright, trademark, or license notice in the
   Software;**
7. **use the Software in violation of applicable law, including the export
   control, sanctions, and data protection laws that apply to you.**

## 4. Ownership

The Software is licensed, not sold. Reallysec and its licensors retain all right,
title, and interest in the Software. All rights not expressly granted in this
Agreement are reserved. This Agreement grants no right to use Reallysec's
trademarks.

Reallysec claims no ownership of Your Data or of AI Output.

If you provide suggestions or feedback about the Software, Reallysec may use them
without restriction or obligation to you. Code contributions to the Open Source
Core are covered by the Contributor License Agreement instead.

## 5. Third-Party Components and Services

The Software includes third-party and open source components, listed in the
THIRD-PARTY-NOTICES file delivered with it. Each is licensed under its own terms,
which govern your use of that component. Nothing in this Agreement limits your
rights under those licenses.

Your Prometheus, Alertmanager and Grafana systems, your exporters, your
Language-Model Providers, your identity provider, and the notification and audit-forwarding services you connect to the
Software are not part of the Software. You obtain them under your own agreements
with their providers. Reallysec does not control them and is not responsible for
their availability, security, content, or handling of data you send to them.

## 6. Data and Privacy

### 6.1 Your Data

The Software runs in your environment. Your Data stays under your control, and you
are responsible for it, including under applicable data protection laws. Reallysec
does not receive Your Data through the Software, except during support access under
Section 6.6.

### 6.2 What the Software sends outside your environment

Apart from destinations configured in the Software (such as your Prometheus,
Alertmanager and Grafana, Language-Model Providers, identity provider, notification channels, and
audit-forwarding targets), the Software sends data outside your environment only as
listed here:

- **License service.** When a License is activated online, and afterwards about
  once every twenty-four (24) hours (at most every forty-eight (48) hours, and
  about every five (5) minutes after a failed attempt) while it remains active,
  the Software sends Reallysec's license service (license.reallysec.com) the
  license identifier, the product identifier and version, a randomly generated
  installation identifier, the host fingerprint (a hash derived from machine
  identifiers; the identifiers themselves are not sent), a timestamp, and a random
  one-time value used to verify the reply. It sends nothing about your Prometheus,
  Alertmanager or Grafana systems. At activation it
  also sends the License key you entered. Shortly before the session issued at
  activation expires, the Software renews it by sending the license identifier,
  product identifier and version, and host fingerprint. Without a License, or with
  a License activated offline, the Software does not contact the license service.
- **Verification-failure report.** If a downloaded release or Content Pack fails
  signature or checksum verification on an installation with an online-activated
  License, the Software sends the license service the license identifier, the
  product identifier, the version concerned, if known, and the reason for the
  failure.
- **Update checks.** When the Software starts, about once every twenty-four (24)
  hours afterwards, and when an administrator checks for or downloads an update,
  the Software requests public release files and public Content Pack files from
  GitHub Releases. These requests carry no customer data
  beyond what any HTTP request carries. Setting `RST_UPDATE_CHECK=0` turns all of
  them off. An installation activated offline does not check for updates.
- **Language models.** The Software sends prompts and query results, which may
  include portions of Your Data, to the language-model and embedding endpoints
  configured in the Software, subject to the field masking settings you select. The
  Software has no built-in endpoint: until you configure one, it sends nothing to
  any Language-Model Provider. Reallysec does not receive that data.

The license service also receives the IP address from which each request comes, as
any internet service does. Nothing sent to Reallysec or to GitHub
under this Section includes the contents of your metrics, alerts, alert rules, or queries.
Reallysec does not use Your Data to train language models.

### 6.3 How Reallysec uses license-service data

Reallysec uses the data in Section 6.2 that reaches its license service, including
the IP address, only to activate and validate Licenses, to enforce Node limits, to
detect tampered releases and misuse of Licenses, to verify usage under Section 8,
and to provide support. Reallysec does not sell this data or use it for
advertising. Reallysec keeps it while your License is active and for up to two (2)
years after it ends, or longer only where the law requires, and then deletes or
anonymizes it. Where any of this data is personal data, Reallysec handles it as
described in its privacy notice at https://reallysec.com/privacy-policy.

### 6.4 Language-Model Providers

**Field masking matches known patterns and field names, such as IP addresses, host
names and user names in metric labels. It reduces, but does not
guarantee to remove, personal or sensitive information in what is sent to a
Language-Model Provider. You choose the Language-Model Provider and the masking
settings. You are responsible for your agreement with the Language-Model Provider,
including whether it may retain your data or use it to train models, and for
complying with the laws that apply to sending data to it.**

### 6.5 International transfers

You decide where Your Data goes, and you are responsible for any requirement that
applies to transferring it to a destination you configure. Reallysec operates the
license service in the Hong Kong Special Administrative Region of China; GitHub
operates GitHub Releases.
Only the data listed in Section 6.2 is sent to them.

### 6.6 Support access

Reallysec accesses your environment or Your Data only when you authorize it in
advance for a specific support request, and only to the extent you authorize.
Reallysec then processes personal data in Your Data only on your behalf and on your
instructions, keeps it confidential, limits access to personnel bound by
confidentiality obligations, and does not keep copies after the support is complete
unless you agree. Where the law that applies to you requires a data processing
agreement (for example, Article 28 of the GDPR), the parties will sign one before
that access begins.

## 7. License Checks, Updates, Support, and Preview Features

**A License is checked when it is activated and, for online activation, at each
contact with the license service under Section 6.2. If the License is revoked or
found invalid, if it has been expired for more than seven (7) days, or if the
Software has been unable to reach the license service for more than three (3) days,
the Enterprise Features stop and the Software continues to run with the features of
the Open Source Core. Your Data is not deleted.** The seven-day period is a
technical allowance for renewal and does not extend the Subscription Term.

Releases and Content Packs are signed by Reallysec, and the Software rejects any
that fail verification. A new release is downloaded and installed only when an
administrator chooses to. By default, a newer Content Pack found during an update
check is applied automatically after it passes verification. An administrator can
turn this off as described in the Documentation.

Reallysec may provide updates during the term of your License. Updates to the Open
Source Core are published under the AGPL. Support, service levels, and maintenance
are provided as set out in your Order or a separate support agreement.

Features marked as preview, beta, or experimental are provided for evaluation.
Reallysec may change or remove them at any time, and Sections 9.1 and 10 do not
apply to them.

## 8. Usage Verification

At Reallysec's written request, no more than once in any twelve (12) month period,
you will provide within thirty (30) days a written statement, signed by an
authorized representative, of the number of Nodes in use with a License.
Installations used without a License are not counted. Reallysec may also rely on
the activation records held by its license service.

If Reallysec has reasonable grounds to believe the statement is wrong, an
independent auditor bound by confidentiality obligations may verify it once, on at
least thirty (30) days' written notice, during your normal business hours, and
remotely where practicable. Reallysec bears the cost, unless the audit shows that
you underpaid the fees due by more than five percent (5%), in which case you will
reimburse the reasonable cost of the audit.

If the verification shows use beyond your License, you will pay the applicable fees
for the excess use under Reallysec's then-current price list.

## 9. Warranty

### 9.1 Limited warranty for paid Licenses

Reallysec warrants that during the Subscription Term the Software, as delivered by
Reallysec, will perform materially in accordance with the Documentation. If it does
not, and you notify Reallysec in writing with reasonable detail during the
Subscription Term, Reallysec will repair or replace the Software. If Reallysec
cannot do so within thirty (30) days of your notice, either party may terminate the
affected License, and Reallysec will refund the fees you prepaid for the unused
remainder of its Subscription Term. **This is your sole and exclusive remedy, and
Reallysec's entire liability, for breach of this warranty.** The warranty does not
apply to trial Licenses, preview features, AI Output, third-party components and
services, releases Reallysec no longer supports, or problems caused by
modification, misuse, or an environment the Documentation does not support.

### 9.2 Disclaimer

**Trial Licenses, preview features, and Enterprise Modules without a License are
provided "as is", without any warranty. Except for Section 9.1, and to the maximum
extent permitted by law, the Software is provided "as is" and "as available",
without warranties of any kind, express or implied, including warranties of
merchantability, fitness for a particular purpose, and non-infringement. Reallysec
does not warrant that the Software will be error-free or uninterrupted, or that it
will detect, prevent, or mitigate any network fault, outage, or security incident.
The Software supports, and does not replace, your own monitoring, change management,
and professional judgment.**

### 9.3 AI Output and Write Actions

**AI Output is generated by language models that Reallysec does not control. It may
be incomplete or wrong, and the same input may produce different output. A qualified
person must review AI Output, including any generated query, triage verdict,
investigation finding, report, or proposed alert rule, before you rely or act on
it.**

**Write Actions are taken only when a user you authorize instructs the Software
to take them (for alert rules, after approval where the Software requires it).
You decide which users may take them, you control the access you grant the
Software to your Prometheus rule files and Alertmanager, and you are
responsible for reviewing each alert rule and silence before you confirm it
and for the effect of the changes you confirm on your monitoring and your
network, including alerts that a silence or a changed rule suppresses.
Reallysec recommends that you try new rules outside production first and keep
backups of your Prometheus configuration.**

## 10. Intellectual Property Indemnity (Paid Licenses)

**10.1 Defense and payment.** If a third party brings a claim against you alleging
that the Software under a paid License, as delivered by Reallysec and used in
accordance with this Agreement and the Documentation, infringes that third party's
patent, copyright, or trademark or misappropriates its trade secret, Reallysec will
defend you against the claim at its own expense and will pay the damages and costs
finally awarded against you, or agreed in a settlement that Reallysec approves in
writing.

**10.2 Procedure.** Reallysec's obligations apply only if you (a) notify Reallysec
in writing promptly enough that its defense is not prejudiced, (b) give Reallysec
sole control of the defense and settlement of the claim, and (c) provide reasonable
cooperation, at Reallysec's expense for your reasonable out-of-pocket costs. You may
take part in the defense with your own counsel at your own expense. Reallysec will
not, without your consent, agree to a settlement that requires you to admit fault or
to do anything other than stop using the Software.

**10.3 Remedies.** If the Software is, or in Reallysec's opinion is likely to be,
held to infringe, Reallysec may at its option and expense (a) obtain the right for
you to continue using it, (b) modify or replace it so that it no longer infringes
without materially reducing its functionality, or (c) if neither is commercially
reasonable, terminate the affected License and refund the fees you prepaid for the
unused remainder of its Subscription Term.

**10.4 Exclusions. Reallysec has no obligation under this Section for any claim to
the extent it arises from: (a) a trial License or preview features; (b) modification
of the Software by anyone other than Reallysec; (c) combination of the Software with
products, data, or processes not provided by Reallysec, where the claim would not
have arisen without the combination; (d) AI Output, or the models and services of
Language-Model Providers; (e) third-party components listed in the
THIRD-PARTY-NOTICES file, or the third-party services described in Section 5;
(f) Your Data or other materials you provide; (g) your continued use of the
allegedly infringing Software after Reallysec has told you to stop or has provided a
modification or update that would have avoided the claim; or (h) your use of the
Software in breach of this Agreement.**

**10.5 Limits. Reallysec's obligations under this Section are subject to the limit
in Section 11.2. This Section states Reallysec's entire liability, and your exclusive
remedy, for any claim that the Software infringes or misappropriates a third party's
intellectual property rights.**

## 11. Limitation of Liability

**11.1 To the maximum extent permitted by law, neither party is liable to the other
for any indirect, incidental, special, consequential, or punitive damages, or for
any loss of profits, revenue, data, or business, even if advised of the possibility
of such damages. This does not limit your liability for breach of Section 3 or your
obligation to pay fees.**

**11.2 To the maximum extent permitted by law, Reallysec's total cumulative
liability arising out of or relating to this Agreement, under any theory of
liability, will not exceed the fees you actually paid to Reallysec for the Software
in the twelve (12) months before the event giving rise to the claim or, for a trial
License, preview features, or Enterprise Modules without a License, the greater of
those fees and one hundred US dollars (US$100).**

**11.3** Nothing in this Agreement limits or excludes a party's liability for
(a) death or personal injury caused by its negligence; (b) fraud or fraudulent
misrepresentation; (c) gross negligence or wilful misconduct; or (d) any other
liability that cannot be limited or excluded under applicable law.

## 12. Term and Termination

This Agreement takes effect when you accept it and continues until it is terminated.
When a License expires or is revoked, the rights it grants end, the Enterprise
Features stop as described in Section 7, and you may keep using the Open Source Core
under the AGPL and the Enterprise Modules under Section 2.4.

Either party may terminate this Agreement if the other materially breaches it and
does not cure the breach within thirty (30) days of written notice. Reallysec may
terminate with immediate effect where Section 14.3 applies. If you terminate for
Reallysec's uncured material breach, Reallysec will refund the fees you prepaid for
the unused remainder of the Subscription Term. Otherwise fees are not refundable,
except where this Agreement or the law provides for a refund.

On termination you must stop using the Enterprise Features, and Reallysec may revoke
your License. Termination does not affect your rights in the Open Source Core under
the AGPL or in the records the Software stored for you. Sections 2.4, 3, 4, 6.3, 6.6,
8, 9.2, 9.3, 10, 11, 12, 15, and 16 survive termination.

## 13. Changes to this Agreement

Reallysec may update this Agreement. Each version of the Software is delivered with
the Agreement that applies to it, and the version number and effective date appear
at the top. For a paid License, the Agreement in effect when your Subscription Term
starts applies until that term ends, and an updated Agreement applies from your next
renewal. For a trial, the Agreement accepted at activation applies.

## 14. Export Control and Sanctions

**14.1 Compliance.** Each party will comply with the export control and economic
sanctions laws that apply to it, to the Software, or to the transaction, including,
where they apply, those of the United Nations, the European Union, the United
Kingdom, the United States, Singapore, and the People's Republic of China.

**14.2 Your representations. You represent that (a) you are not identified on, and
are not owned or controlled by a person identified on, a restricted-party or
sanctions list under those laws that prohibits Reallysec from supplying the Software
to you; and (b) you will not use the Software for an end use prohibited by those
laws. You will notify Reallysec promptly if either statement stops being true.**

**14.3 Suspension.** If supplying the Software or a License to you would violate
those laws, Reallysec may suspend or terminate your License without liability. Where
the law permits, Reallysec will refund the fees you prepaid for the unused remainder
of the Subscription Term.

## 15. Governing Law and Disputes

This Agreement is governed by the laws of Singapore, excluding its conflict-of-laws
rules. The United Nations Convention on Contracts for the International Sale of Goods
does not apply. The parties will first try to resolve any dispute through good-faith
negotiation. **Any dispute arising out of or in connection with this Agreement that is
not resolved within thirty (30) days will be referred to and finally resolved by
arbitration administered by the Singapore International Arbitration Centre under its
rules in force when the arbitration begins. The seat of arbitration is Singapore, the
tribunal consists of one arbitrator, and the language of arbitration is English.**
Either party may ask a competent court for urgent interim relief, including to protect
its intellectual property.

## 16. General

- **Entire agreement.** This Agreement, together with your Order, is the entire
  agreement between you and Reallysec regarding the Software and supersedes all prior
  understandings. If your Order conflicts with this Agreement, the Order prevails.
  Terms printed on or attached to your purchase order do not apply. This Agreement
  does not supersede the AGPL or any third-party license.
- **Assignment.** You may not assign this Agreement or the License without
  Reallysec's written consent, except to a successor to all or substantially all of
  your business that agrees to this Agreement. Reallysec may assign this Agreement to
  an affiliate or a successor to its business.
- **Force majeure.** Neither party is liable for a delay or failure to perform, other
  than a payment obligation, caused by events beyond its reasonable control.
- **Notices.** Notices to Reallysec go to the contact address in your Order or, if
  none, to info@reallysec.com. Notices to you go to the contact details in your Order
  or License.
- **Severability and waiver.** If any provision is held unenforceable, the remaining
  provisions remain in effect. Failure to enforce a provision is not a waiver.
- **Business use.** The Software is offered for business use, not to consumers.
- **Trademarks.** Prometheus® is a registered trademark of The Linux Foundation
  in the United States and/or other countries. The Software is an independent
  product and is not affiliated with, endorsed by, or sponsored by The Linux
  Foundation or the Prometheus project. References to Prometheus identify the
  platform the Software works with. Grafana and other names may be trademarks
  of their respective owners.
- **Language.** The English version of this Agreement prevails over any translation.

Contact: info@reallysec.com · https://reallysec.com
