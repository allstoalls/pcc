// The roots come from a file, as on other systems, and not from the frameworks of macOS.

package x509

import "os"

func loadSystemRoots() (*CertPool, error) {
	file, directory := os.Getenv("SSL_CERT_FILE"), os.Getenv("SSL_CERT_DIR")
	if file == "" && directory == "" {
		file = "/etc/ssl/cert.pem"
	}
	return loadOnDiskRoots(file, directory)
}

func (c *Certificate) systemVerify(opts *VerifyOptions) (chains [][]*Certificate, err error) {
	return nil, nil
}
