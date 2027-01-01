package abi

func EscapeNonString[T any](v T) {}

func EscapeToResultNonString[T any](v T) T { return v }
