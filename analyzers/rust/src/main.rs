mod measure;
use serde::Deserialize;
use std::io::{self, Read};

#[derive(Deserialize)]
struct Input {
    files: Vec<InputFile>,
}
#[derive(Deserialize)]
struct InputFile {
    file: String,
    source: String,
    category: String,
}

fn run() -> Result<(), Box<dyn std::error::Error>> {
    let mut input = String::new();
    io::stdin()
        .take(128 * 1024 * 1024)
        .read_to_string(&mut input)?;
    let envelope: serde_json::Value = serde_json::from_str(&input)?;
    if let Some(checks) = envelope.get("versionChecks").and_then(|v| v.as_array()) {
        let mut matches = Vec::new();
        for check in checks {
            let req = semver::VersionReq::parse(
                check["requirement"].as_str().ok_or("Missing requirement")?,
            )?;
            let version =
                semver::Version::parse(check["version"].as_str().ok_or("Missing version")?)?;
            matches.push(req.matches(&version));
        }
        println!("{}", serde_json::to_string(&matches)?);
        return Ok(());
    }
    if let Some(text) = envelope.get("manifestText").and_then(|s| s.as_str()) {
        let value: toml::Value = toml::from_str(text)?;
        println!("{}", serde_json::to_string(&value)?);
        return Ok(());
    }
    let request: Input = serde_json::from_str(&input)?;
    let results: Vec<_> = request
        .files
        .iter()
        .map(|f| measure::file(&f.file, &f.source, &f.category))
        .collect();
    println!("{}", serde_json::to_string(&results)?);
    Ok(())
}
fn main() {
    if let Err(error) = run() {
        eprintln!("Rust source collection failed: {error}");
        std::process::exit(2);
    }
}
