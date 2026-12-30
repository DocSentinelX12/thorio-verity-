//! OS-native credential storage. No plaintext fallback is provided.

use keyring::Entry;

const SERVICE: &str = "com.thorio.verity";

fn validate_id(id: &str) -> Result<(), String> {
    let valid_characters = id.chars().all(|character| {
        character.is_ascii_alphanumeric() || matches!(character, '.' | '_' | '-')
    });
    if id.is_empty() || id.len() > 64 || !valid_characters {
        return Err(
            "Credential label must be 1-64 letters, numbers, dots, underscores, or hyphens."
                .to_string(),
        );
    }
    Ok(())
}

fn entry(id: &str) -> Result<Entry, String> {
    validate_id(id)?;
    Entry::new(SERVICE, &format!("agent-api-key:{id}"))
        .map_err(|_| "The operating-system credential store is unavailable.".to_string())
}

fn validate_secret(secret: &str) -> Result<(), String> {
    let valid_secret = !secret.is_empty()
        && secret.len() <= 8192
        && secret.chars().all(|character| character.is_ascii_graphic());
    if !valid_secret {
        return Err("API key must be 1-8192 printable ASCII characters.".to_string());
    }
    Ok(())
}

pub fn save(id: &str, secret: &str) -> Result<(), String> {
    validate_secret(secret)?;
    entry(id)?
        .set_password(secret)
        .map_err(|_| {
            "The API key could not be saved to the operating-system credential store."
                .to_string()
        })
}

pub fn get(id: &str) -> Result<String, String> {
    entry(id)?.get_password().map_err(|_| {
        "The saved credential was not found or the operating-system credential store is unavailable."
            .to_string()
    })
}

pub fn delete(id: &str) -> Result<(), String> {
    entry(id)?.delete_credential().map_err(|_| {
        "The saved credential could not be deleted from the operating-system credential store."
            .to_string()
    })
}

#[cfg(test)]
mod tests {
    use super::{validate_id, validate_secret};

    #[test]
    fn accepts_bounded_simple_labels() {
        assert!(validate_id("support-agent_2.v1").is_ok());
    }

    #[test]
    fn rejects_empty_long_or_path_like_labels() {
        for id in ["", "../secret", "contains spaces", "bad:name"] {
            assert!(validate_id(id).is_err());
        }
        let long_id = "x".repeat(65);
        assert!(validate_id(&long_id).is_err());
    }

    #[test]
    fn accepts_and_rejects_expected_secret_shapes() {
        assert!(validate_secret("sk-test-12345").is_ok());
        assert!(validate_secret("").is_err());
        assert!(validate_secret("contains space").is_err());
        assert!(validate_secret("line\\nbreak").is_err());
        let long_secret = "x".repeat(8193);
        assert!(validate_secret(&long_secret).is_err());
    }
}
