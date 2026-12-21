# Build a BariStore module

These instructions describe the 1.6.0-alpha.2 test build. The package API is experimental. Start with **Labels**, which lets someone choose a display name before installation. It needs no server, device access or Apple account.

## Try a first package

1. Open [examples/rename.json](examples/rename.json). Change its name, author and ID. Use a permanent reverse-domain ID that you control. For the first test you can leave the sample unchanged.
2. From the source tree run `python3 docs/modules/pack.py docs/modules/examples/rename.json Labels.bsm`. The packer checks the manifest and prints the package digest. It refuses to overwrite a file.
3. Transfer Labels.bsm to Files. Open **Options → Modules → Add module → From Files**. Read the permission list. Sensitive requests appear in bold red at the top. This example is unsigned. You can also serve it over public HTTPS and select **From URL**.
4. On an app page open Advanced → Labels → Display name. Choose Work Notes and tap Install. The review shows what the original name will become. Cancel to test the preview without installing anything.
5. Turn off the main switch. The module disappears from app pages. Turn it back on and your individual settings return. To start with modules disabled use `baristore --safe-mode`.

If you prefer a manual build, zip a single UTF-8 file named `module.json` at the archive root and name the archive `Labels.bsm`. Keep the complete package and expanded manifest each under 512 KiB. Use stored or deflated ZIP entries. Extra members, duplicate keys, unknown fields and executable scripts are rejected.

## Choose features

An app listing is optional. A news feed, a language pack or one install option can be a complete module. The required fields are `apiVersion` (1), `id`, `name`, `author` and `version` (three decimal components). IDs use lower-case ASCII letters, digits, periods and hyphens. The ID `manager.json` is reserved. Start with a letter and include a period or hyphen between components. Keep names under 80 characters. Permission prompts are derived from the actual fields.

| Optional field | Example or behavior |
| --- | --- |
| icon | A single Base64 PNG without a data URL prefix, up to 64 KiB and 1024 × 1024. Used for the module and its actions. |
| sources | An array of up to 100 public HTTPS source URLs. The Sources action asks before using BariStore's normal importer. |
| featured | Up to 24 catalog bundle IDs or direct IPA listings. See the catalog example below. |
| folder | Up to 24 original bundle IDs. A custom ID or team suffix applied by BariStore does not change the match. The host builds the My Apps view. |
| news | An array of objects with a plain title and body. The module's News entry opens an article picker. |
| language | A name and strings dictionary. See [the Italian example](examples/italiano.json) for the complete navigation allowlist. Select the pack under Language. Account, permission and signing text stays under host control. |
| commands | A dictionary from a simple lower-case command name to settings, sources, featured, folder, news or requests. Declare the respective feature too. |
| settings | Boolean switches for declared features such as news, folder or processor. Installation choices stay on the app page. |
| targets | An optional list of original IPA bundle IDs. It limits the installation controls and alternative installer to matching apps. |
| installOptions | Up to 16 app-specific switches or pickers, each with its own title and default. |
| processor | A fixed request for rename (string), icon (true to use the module PNG), increased_memory or remove_extensions (booleans). |
| renameChoices | A list of up to 12 names including the default rename value. The user can choose one in Advanced. |
| conflicts | A list of incompatible module IDs. Listing on either side is enough. |
| wasm | Optional Base64 eligibility check. See below. |
| destination | An alternative installer. See below. |
| requests | A list containing apps, pairing or certificate. See below. |
| updateURL | A direct public HTTPS URL to the next .bsm package, not a release page. |

## List apps in the catalog

Use a `featured` entry like the following in your manifest.

```json
{
  "featured": [
    {"bundleID":"org.example.puzzle","name":"Puzzle","category":"games","version":"1.0","ipa":"https://example.org/puzzle.ipa"}
  ]
}
```

The app joins its regular Featured category, search and All apps. Its detail page shows the module name. Sources → Module sources lists the provider separately from ordinary sources. Disabling it hides its listings. Supported categories are `games`, `entertainment`, `stores`, `utilities`, `developer`, `photo-video`, `social`, `lifestyle` and `other`. Each direct bundle ID must be unique within the module. The host checks the downloaded IPA's identifier before signing.

A string entry references a matching app in an existing source and retains that source's attribution. Legacy entries with only a name and IPA URL use the normal Add IPA flow. Use a bundle ID for a full catalog page.

## Add a destination

```json
{
  "destination": {
    "mode": "with",
    "scheme": "examplecontainer",
    "all": ["org.example.container"],
    "any": ["org.example.helper", "org.example.helper2"],
    "absent": ["org.example.conflict"]
  }
}
```

Use mode `to` or `with`. Omit unneeded conditions. All entries in all, one in any if supplied, and none in absent must be installed. The receiving app must support `examplecontainer://install?url=…`. After approval the host sends the encoded download address or a temporary local URL for a picked IPA. Any app registering the scheme might receive it. Only use a trusted target. Never put credentials in this URL. The host revokes the temporary share after completion, cancellation or timeout. No installation result from the receiving app is assumed.

## Configure installation

Use `installOptions` to define a switch or a picker without adding anything to the catalog. The following example only appears on the app with the original ID `org.example.notes`.

```json
{
  "targets": ["org.example.notes"],
  "installOptions": [
    {
      "id": "edition",
      "title": "Notebook edition",
      "default": 1,
      "choices": [
        {"label":"Personal","changes":{"rename":"Notes Plus"}},
        {"label":"Work","changes":{"rename":"Work Notes"}}
      ]
    },
    {
      "id": "large",
      "title": "Large notebooks",
      "default": false,
      "changes": {"entitlements":{"com.apple.developer.kernel.increased-memory-limit":true}}
    }
  ]
}
```

For a switch use `changes` and a boolean default. For a picker use 2–12 `choices` with a label and changes per choice. Zero means Off, 1 selects the first choice. Omitting the default starts off. The user can change either kind of control under Advanced before approving the installation. Pick a unique lowercase option ID starting with a letter. Digits and underscores are allowed. Option-level `targets` can further narrow the package's target list. Both lists use exact original IDs. The host rechecks the actual IPA before it applies any changes, independently of the custom signing ID.

Supported changes are `rename`, `icon`, `remove_extensions` and `increased_memory`. The `entitlements` form above requests the same memory capability. The host accepts only that verified operation and checks the profile. Modules cannot execute arbitrary signing code, add unapproved entitlements or obtain a signing key. A request is not a guarantee that Apple will grant the capability.

BariStore owns the review sheet, signing and installation. Even a default-on change requires explicit review. It has no access to the original archive, profiles, signing material, logs or other module data. A conflict in even one field blocks the combination. A revision change invalidates a pending approval. Accepted options belong to the installed app for later re-signing. The module itself does not rerun on refresh.

The sandbox in this alpha supports a small integer decision function, not arbitrary binary transformations. Export `accept(i32) -> i32`. Input bit 0 means Remove Extensions, bit 1 means Increased Memory Limit. Returning 1 allows the declared patch. Other results, a trap or a timeout stop it. Only type, function, export and code sections are allowed. No memory, imports, DOM or host callbacks. The code must fit 32 KiB. BariStore runs it in a disposable worker with a 1.2 second deadline. [The example](examples/sandbox.json) accepts every input. Its WebAssembly text is `(module (func (export "accept") (param i32) (result i32) i32.const 1))`. WebKit support on an actual device is still unverified.

## Exchange data with a cooperating app

Declare a request and let the user choose a target installed by BariStore. The module receives no return data. The host checks the target on the paired device and writes one fixed file under its Documents directory. If the device refuses access the request fails. The receiving app is responsible for importing and deleting the delivered file.

* `apps` sends names and IDs for the intersection of the module folder and BariStore's installed records as BariStore-Apps.json. The user chooses Share or Cancel for every transfer. To block future requests open Module settings → Permissions → Revoke access. To re-enable requests turn on App access.
* `pairing` sends BariStore-Pairing.plist after a one-time prompt. The receiving app gains sensitive device access.
* `certificate` sends BariStore-Certificate.p12 for the matching signing certificate after a one-time prompt. The password is displayed to the user. Never request it in a module. A missing or mismatched certificate stops the transfer.

This contract sends data to a selected app. It does not grant a general incoming API to any caller with a custom URL scheme. The module cannot choose the output path or an upload endpoint. The built-in SideStore and AltStore integrations have their own prompts. Each transfer requires a fresh confirmation.

## Links and Shortcuts

```sh
baristore module add https://example.org/labels.bsm
baristore module list
baristore module org.example.labels configure
baristore --safe-mode
```

Shortcuts lists declared commands. They open host UI and use the same permission checks. For links use the [link maker](../links.html). A direct example is `ashell://baristore%20module%20add%20https%3A%2F%2Fexample.org%2Flabels.bsm`.

An action link uses `baristore open action.<base64url>` with an unpadded UTF-8 JSON array. The encoded part has a limit of 4096 characters. Each step contains one key. Include up to 12 steps, with an optional final app or ipa. A module is optional.

```json
[{"module":"https://example.org/labels.bsm"},{"source":"https://example.org/apps.json"},{"app":"org.example.notes"}]
```

Review the sequence before continuing. Each package has its own prompts. A cancellation or failure stops later steps. Completed imports remain. A final app opens the normal install page. No link can approve a processor or grant access.

## Sign, update and publish

Generate a dedicated signing key outside the project and keep it private. Never reuse an Apple key. With OpenSSL and Python cryptography installed on a development computer, use these commands.

```sh
openssl genpkey -algorithm Ed25519 -aes-256-cbc -out /secure/path/module.pem
python3 docs/modules/pack.py my.json Example.bsm --key /secure/path/module.pem
```

The optional signature.json contains Base64 key and signature fields. Sign the exact bytes of module.json. Publish the SHA-256 fingerprint of your public key independently. A new key cannot replace an installed package. A signature establishes continuity, not author identity or quality. Publish a higher version at the declared updateURL. Updates checks the package without executing it. Unsigned packages always require manual review. Update All accepts only a verified same-key package whose only changes are the version or the contents of an existing news section. Other updates require review.

A repository serves `{"schema":1,"modules":[{"id":"org.example.labels","name":"Labels","url":"https://example.org/Labels.bsm","sha256":"…"}]}`. Supply the full lowercase SHA-256 of the archive. Each entry is checked again when downloaded. Users can add a repository by URL. The proposed community repository is separate and has not been published.

Removing a module deletes its package, preferences and access preferences. Installed apps, applied app options, explicitly imported sources and files already delivered to another app are independent user data. Remove those separately if necessary.
