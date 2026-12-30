# Other languages

`forge.py` can test and register a server in any language that can speak MCP over stdin and stdout. Python and TypeScript have templates. For the rest, use `--lang other` and the official SDK.

## Official SDKs

| Language | SDK | Typical `--build` | Typical `--run` |
|---|---|---|---|
| Go | github.com/modelcontextprotocol/go-sdk | `go build -o server .` | `./server` |
| Rust | github.com/modelcontextprotocol/rust-sdk (crate `rmcp`) | `cargo build --release` | `./target/release/NAME` |
| C# | github.com/modelcontextprotocol/csharp-sdk | `dotnet publish -c Release -o dist` | `dotnet dist/NAME.dll` |
| Java | github.com/modelcontextprotocol/java-sdk | `mvn -q package` | `java -jar target/NAME.jar` |
| Kotlin | github.com/modelcontextprotocol/kotlin-sdk | `./gradlew installDist` | `build/install/NAME/bin/NAME` |
| Ruby | github.com/modelcontextprotocol/ruby-sdk | `bundle install` | `ruby server.rb` |
| PHP | github.com/modelcontextprotocol/php-sdk | `composer install` | `php server.php` |
| Swift | github.com/modelcontextprotocol/swift-sdk | `swift build -c release` | `.build/release/NAME` |

For a language that is not listed, tell the user that there is no official SDK and suggest a Python or TypeScript server that calls their program instead.

## Steps

1. Check that the toolchain is installed. If it is not, ask before installing it.
2. Open the SDK's README and its stdio server example, and copy the current API from there. Do not write SDK code from memory: these APIs change between versions.
3. Create the project, for example:

   ```bash
   $FORGE new weather_go --lang other --build "go build -o server ." --run "./server"
   ```

4. Write the source and the language's own project file in that folder. Commit to exact SDK versions through its lock file.
5. Write `cases.json` and run `test`, the same as for any other server.

## What the server must do

- Use the stdio transport, and log only to stderr.
- Give every tool a description, every parameter a description, and every tool a `readOnlyHint` annotation.
- Return tool failures as error results (`isError: true`) with a message that says how to fix them.
- Return JSON text or structured content if you want to use `json` checks in `cases.json`.
- Read secrets from environment variables named under `env` in `forge.json`.

## Notes

- `--build` can be repeated. Steps run in order from the project folder, with no shell, so pipes and `&&` do not work.
- `--run` takes a program and arguments. Paths inside the project become absolute when it is registered.
- Edit `build` and `run` in `forge.json` to change them later, then test and `register --replace`.
