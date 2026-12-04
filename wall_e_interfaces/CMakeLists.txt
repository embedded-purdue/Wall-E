cmake_minimum_required(VERSION 3.8)
project(wall_e_interfaces)

find_package(ament_cmake REQUIRED)
find_package(rosidl_default_generators REQUIRED)
find_package(geometry_msgs REQUIRED)

rosidl_generate_interfaces(${PROJECT_NAME}
  "action/SearchFor.action"
  "action/NavigateTo.action"
  "action/Express.action"
  "action/LookAt.action"
  "action/GetObject.action"
  "action/PutObject.action"
  "action/Crush.action"
  "srv/IsVisible.srv"
  "srv/IsAt.srv"
  DEPENDENCIES geometry_msgs
)

ament_export_dependencies(rosidl_default_runtime)
ament_package()
