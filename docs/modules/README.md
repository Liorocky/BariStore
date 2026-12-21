# Make your first BariStore module

A module is a small `.bsm` file. It can do just one thing. This example adds a name option to an app’s **Advanced** menu.

### 1. Create a file

Save this as **module.json** in a new folder.

```json
{
  "apiVersion": 1,
  "id": "org.example.work",
  "name": "Work",
  "author": "Your name",
  "version": "1.0.0",
  "installOptions": [
    {
      "id": "label",
      "title": "Use work name",
      "changes": {"rename": "Work Notes"}
    }
  ]
}
```

Replace `Work Notes` with the name you want. Choose your own unique ID before sharing.

### 2. Package it

Compress **module.json** by itself into a ZIP. Rename the ZIP to **Work.bsm**.

<details>
<summary>Prefer a command?</summary>

From the BariStore source folder, put `module.json` beside the README and run

```sh
python3 docs/modules/pack.py module.json Work.bsm
```

</details>

### 3. Try it

1. In BariStore, open **Options → Modules → Add module → From Files**.
2. Pick **Work.bsm**. Review the permissions. Your own example is unsigned.
3. Open an app and turn on **Advanced → Work → Use work name**.
4. Tap **Install**. Choose a signer if asked. Check the proposed name and tap **Cancel** to finish the test.

**Missing the option?** Check that both module switches are on. If the file is rejected, open the ZIP and check that `module.json` is at the top level.

### What would you like to build?

| Goal | Start here |
| --- | --- |
| Write your own code | [Run a sample program](runtime.md) |
| Supply modified builds | [IPA builds](runtime.md#supply-a-processed-ipa) |
| Require a provider login | [Private downloads](reference.md#offer-a-private-download) |
| Offer several names | [Name picker](examples/rename.json) |
| Show a feature for one app | [Target an app](reference.md#configure-installation) |
| List apps or share news | [Catalog](reference.md#list-apps-in-the-catalog) · [News](examples/collection.json) |
| Translate menus | [Language pack](examples/italiano.json) |
| Add a command | [Links and Shortcuts](reference.md#links-and-shortcuts) |
| Share an update | [Signing and publishing](reference.md#sign-update-and-publish) |

[All features and limits](reference.md)

### Before you install

1. Check the publisher and permissions. Unsigned modules need manual updates. A signature alone cannot tell you whether an app is safe.
2. Review the changes. BariStore applies supported edits and signs the app. Modules cannot read your Apple ID, pairing record or private keys.
3. Check the receiving app. Approve each certificate or pairing transfer separately. The recipient gets a real copy. **Permissions → Revoke access** stops future requests. It cannot retrieve files already shared.

Use **Options → Modules → Enable modules** to pause everything without losing your settings.

For a store, use [protected downloads](reference.md#offer-a-private-download). The listing stays public. Your site can offer a Return to BariStore link. The user taps Download and BariStore verifies approval over HTTPS. The link carries no login data.

For a companion app, implement the [install handoff](reference.md#add-a-destination). BariStore can open the receiver's install URL after approval. A debugger companion can accept an IPA link this way. The interface does not provide an interactive debugging session or a general two-way message channel.
