// MIT License, see LICENSE
// Copyright (c) 2026 Rysana, Inc.

namespace Emit {
struct JavaScript::Class {
    Node* node;
    Str name;
    Node* constructor = nullptr;
    bool is_derived = false, is_decorated = false;
    bool moves_fields = false;
    Pieces fields;
    Pieces assignments;
    Pieces keys;
    Pieces statics;
    Pieces decorators;
    Node* metadata_of = nullptr;
    Str line, step;
};

}
