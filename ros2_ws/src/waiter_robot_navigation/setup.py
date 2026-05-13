from setuptools import setup

setup(
    name="waiter_robot_navigation",
    version="2.0.0",
    packages=["waiter_robot_navigation"],
    install_requires=["setuptools"],
    entry_points={
        "console_scripts": [
            "table_navigator = waiter_robot_navigation.table_navigator:main",
        ],
    },
)
