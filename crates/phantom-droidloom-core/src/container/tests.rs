//! Tests for the container backends.

#[cfg(test)]
mod tests {
    use crate::container::droidloom::parse_wm_size;
    use crate::container::waydroid::parse_status_ip;

    #[test]
    fn wm_size_is_parsed() {
        assert_eq!(parse_wm_size("Physical size: 1920x1080"), Some((1920, 1080)));
    }

    #[test]
    fn wm_size_ignores_other_lines() {
        let text = "Override size: 800x600\nPhysical size: 1920x1080\n";
        assert_eq!(parse_wm_size(text), Some((1920, 1080)));
    }

    #[test]
    fn wm_size_rejects_garbage() {
        assert_eq!(parse_wm_size("no size here"), None);
    }

    #[test]
    fn status_ip_is_parsed() {
        let text = "Session:\tRUNNING\nIP address:\t192.168.240.112\n";
        assert_eq!(parse_status_ip(text), Some("192.168.240.112".to_string()));
    }

    #[test]
    fn status_ip_is_missing_when_absent() {
        assert_eq!(parse_status_ip("Session:\tSTOPPED\n"), None);
    }
}
