// Link with the unmodified c10/core/AutogradState.cpp and GradMode.cpp.
// Return 42 only after the data, nested RAII and worker checks have passed.
#include <c10/core/GradMode.h>

using c10::AutogradState;
using c10::GradMode;

#if defined(__APPLE__)
struct _opaque_pthread_t;
struct _opaque_pthread_attr_t;
extern "C" int pthread_create(_opaque_pthread_t **, const _opaque_pthread_attr_t *,
                              void *(*)(void *), void *);
extern "C" int pthread_join(_opaque_pthread_t *, void **);

static AutogradState *parent_state;
static int completed;

static void *check_child(void *) {
    AutogradState &state = AutogradState::get_tls_state();
    if (&state == parent_state || !GradMode::is_enabled()) return nullptr;
    if (state.get_inference_mode() || !state.get_fw_grad_mode()) return nullptr;
    if (state.get_view_replay_enabled() || !state.get_grad_layout_enforcement_enabled()) return nullptr;
    {
        c10::NoGradGuard guard;
        if (GradMode::is_enabled()) return nullptr;
        state.set_view_replay_enabled(true);
    }
    if (!GradMode::is_enabled() || !state.get_view_replay_enabled()) return nullptr;
    completed = 1;
    return nullptr;
}
#endif

int main() {
    AutogradState &state = AutogradState::get_tls_state();
    if (!GradMode::is_enabled() || state.get_inference_mode()) return 1;
    if (!state.get_fw_grad_mode() || !state.get_multithreading_enabled()) return 2;
    if (state.get_view_replay_enabled() || !state.get_grad_layout_enforcement_enabled()) return 3;
    {
        c10::NoGradGuard guard;
        if (GradMode::is_enabled()) return 4;
        {
            c10::AutoGradMode inner(true);
            if (!GradMode::is_enabled()) return 5;
        }
        if (GradMode::is_enabled()) return 6;
    }
    if (!GradMode::is_enabled()) return 7;
    GradMode::set_enabled(false);
    if (state.get_grad_mode()) return 8;
    AutogradState other(true, true, false, false);
    AutogradState::set_tls_state(other);
    if (!state.get_grad_mode() || !state.get_inference_mode()) return 9;
    if (state.get_fw_grad_mode() || state.get_multithreading_enabled()) return 10;
    if (state.get_view_replay_enabled() || !state.get_grad_layout_enforcement_enabled()) return 11;
#if defined(__APPLE__)
    parent_state = &state;
    GradMode::set_enabled(false);
    for (int i = 0; i < 4; ++i) {
        _opaque_pthread_t *thread;
        completed = 0;
        if (pthread_create(&thread, nullptr, check_child, nullptr)) return 12;
        if (pthread_join(thread, nullptr)) return 13;
        if (!completed || GradMode::is_enabled() || state.get_view_replay_enabled()) return 14;
        if (!state.get_inference_mode() || state.get_fw_grad_mode()) return 15;
    }
#endif
    return 42;
}
