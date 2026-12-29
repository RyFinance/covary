// Run the checkout's isolated Python in the native macOS application process.
#include <Python.h>
#include <unistd.h>

static void check(PyStatus status) {
    if (PyStatus_Exception(status)) Py_ExitStatusException(status);
}

int main(int argc, char **argv) {
    if (chdir(CHECKOUT) != 0) return 1;
    PyConfig config;
    PyConfig_InitIsolatedConfig(&config);
    check(PyConfig_SetBytesArgv(&config, argc, argv));
    check(PyConfig_SetBytesString(&config, &config.program_name, INTERPRETER));
    check(PyConfig_SetBytesString(&config, &config.executable, INTERPRETER));
    check(PyConfig_SetString(&config, &config.run_module, L"triptych.desktop"));
    check(Py_InitializeFromConfig(&config));
    PyConfig_Clear(&config);
    return Py_RunMain();
}
