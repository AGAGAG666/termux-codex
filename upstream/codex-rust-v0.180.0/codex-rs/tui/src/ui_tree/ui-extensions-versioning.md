# UI extensions versioning

The UI tree renderer owns one integer version across extension points. Each
client reports the version it can render. For example, statusline providers
receive it in `app.ui_extensions_version`. The first GA version is 1.

The [manifest](ui-extensions-versioning.json) records the current version and
the first version that supports each element, property, and named string value.
A provider can use a feature when its entry is at or below the client version.
Use the types for valid combinations. The manifest does not describe numeric
limits, free-form strings, or layout behavior.
