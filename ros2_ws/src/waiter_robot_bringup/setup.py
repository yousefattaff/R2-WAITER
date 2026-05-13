from setuptools import setup
import os
from glob import glob

setup(
    name="waiter_robot_bringup",
    version="2.0.0",
    packages=[],
    install_requires=["setuptools"],
    data_files=[
        ("share/ament_index/resource_index/packages", ["resource/waiter_robot_bringup"]),
        ("share/waiter_robot_bringup", ["package.xml"]),
        (os.path.join("share", "waiter_robot_bringup", "launch"),
         glob("launch/*.launch.py")),
        (os.path.join("share", "waiter_robot_bringup", "config"),
         glob("config/*")),
        (os.path.join("share", "waiter_robot_bringup", "worlds"),
         glob("worlds/*")),
    ],
    entry_points={"console_scripts": []},
)
