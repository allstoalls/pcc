package main

func produce(a, b uint32) string {
    data := make([]byte, 0, 8)
    data = appendBytes(data, a, b)
    return string(data)
}

func appendBytes(b []byte, args ...uint32) []byte {
	for _, arg := range args {
		b = append(b,
			byte((arg >> 0)),
			byte((arg >> 8)),
			byte((arg >> 16)),
			byte((arg >> 24)))
	}
	return b
}
