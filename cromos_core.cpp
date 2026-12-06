#include <pybind11/pybind11.h>
#include <string>

namespace py = pybind11;

std::string status_cromos() {
    return "Nucleo C++ ativo na memoria";
}

int somar_metricas(int a, int b) {
    return a + b;
}

PYBIND11_MODULE(cromos_core, m) {
    m.doc() = "Modulo nativo em C++ para o comando /cromos";
    m.def("status_cromos", &status_cromos, "Retorna o status do nucleo C++");
    m.def("somar_metricas", &somar_metricas, "Soma dois valores em C++");
}