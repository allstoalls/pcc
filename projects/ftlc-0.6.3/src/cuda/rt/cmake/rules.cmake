# FTLC takes nvcc's options: CMake and projects choose them by this name.
set(CMAKE_CUDA_COMPILER_ID NVIDIA)
include(Compiler/NVIDIA-CUDA)
# What is different with FTLC.
set(CMAKE_CUDA_COMPILER_HAS_DEVICE_LINK_PHASE FALSE)   # the link compiles the device code
set(_CMAKE_CUDA_EXTRA_FLAGS "")
unset(_CMAKE_CUDA_OPTIX_FLAG)
set(CMAKE_CUDA_VERBOSE_FLAG "")
set(CMAKE_CUDA_COMPILE_OPTIONS_PIE "")
set(CMAKE_CUDA_COMPILE_OPTIONS_PIC "")
set(CMAKE_CUDA_COMPILE_OPTIONS_VISIBILITY "")
foreach(v 03 11 14 17 20 23 26)
  set(CMAKE_CUDA${v}_STANDARD_COMPILE_OPTION "-std=c++${v}")
  set(CMAKE_CUDA${v}_EXTENSION_COMPILE_OPTION "-std=gnu++${v}")
endforeach()
