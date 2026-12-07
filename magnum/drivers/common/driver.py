# Copyright 2014 NEC Corporation.  All rights reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License"); you may
# not use this file except in compliance with the License. You may obtain
# a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
# WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
# License for the specific language governing permissions and limitations
# under the License.

import abc
from importlib import metadata

from oslo_config import cfg
from oslo_log import log as logging
from oslo_versionedobjects import base as ovo_base
from stevedore import driver
from stevedore import exception as stevedore_exception

from magnum.common import exception
from magnum.objects import cluster_template

CONF = cfg.CONF
LOG = logging.getLogger(__name__)


class Driver(object, metaclass=abc.ABCMeta):

    definitions = None
    beta = False

    @classmethod
    def load_entry_points(cls):
        for entry_point in metadata.entry_points(group='magnum.drivers'):
            if entry_point.name not in CONF.drivers.disabled_drivers:
                yield entry_point, entry_point.load()

    @classmethod
    def get_drivers(cls):
        """Retrieves cluster drivers from python entry_points.

        Example:

        With the following classes:
        class Driver1(Driver):
            provides = [
                ('server_type1', 'os1', 'coe1')
            ]

        class Driver2(Driver):
            provides = [
                ('server_type2', 'os2', 'coe2')
            ]

        And the following entry_points:

        magnum.drivers =
            driver_name_1 = some.python.path:Driver1
            driver_name_2 = some.python.path:Driver2

        get_drivers will return:
            {
                (server_type1, os1, coe1):
                    {'driver_name_1': Driver1},
                (server_type2, os2, coe2):
                    {'driver_name_2': Driver2}
            }

        :return: dict
        """

        if not cls.definitions:
            cls.definitions = dict()
            for entry_point, def_class in cls.load_entry_points():
                for cluster_type in def_class().provides:
                    cluster_type_tuple = (cluster_type['server_type'],
                                          cluster_type['os'],
                                          cluster_type['coe'])
                    providers = cls.definitions.setdefault(cluster_type_tuple,
                                                           dict())
                    providers['entry_point_name'] = entry_point.name
                    providers['class'] = def_class

        return cls.definitions

    @classmethod
    def get_driver(cls, server_type, os, coe, driver_name=None):
        """Get Driver.

        Returns the Driver class for the provided cluster_type.

        With the following classes:
        class Driver1(Driver):
            provides = [
                ('server_type1', 'os1', 'coe1')
            ]

        class Driver2(Driver):
            provides = [
                ('server_type2', 'os2', 'coe2')
            ]

        And the following entry_points:

        magnum.drivers =
            driver_name_1 = some.python.path:Driver1
            driver_name_2 = some.python.path:Driver2

        get_driver('server_type2', 'os2', 'coe2')
        will return: Driver2

        :param server_type: The server_type the cluster definition will build
                            on
        :param os: The operating system the cluster definition will build on
        :param coe: The Container Orchestration Environment the cluster will
                    produce

        :return: class
        """

        cluster_type = (server_type, os, coe)

        # if driver_name is specified, use that
        if driver_name:
            if driver_name in CONF.drivers.disabled_drivers:
                raise exception.ClusterDriverNotSupported(
                    driver_name=driver_name)
            try:
                driver_cls = driver.DriverManager("magnum.drivers",
                                                  driver_name).driver
            except stevedore_exception.NoMatches:
                raise exception.ClusterDriverNotSupported(
                    driver_name=driver_name)
            if (driver_cls.beta and
                    driver_name not in CONF.drivers.enabled_beta_drivers):
                LOG.info("Driver %s is beta "
                         "and needs to be explicitly enabled with "
                         "[drivers]/enabled_beta_drivers.", driver_name)
                raise exception.ClusterTypeBetaNotEnabled(
                    server_type=server_type,
                    os=os,
                    coe=coe,
                    driver_name=driver_name)
            return driver_cls()

        definition_map = cls.get_drivers()

        if cluster_type not in definition_map:
            supported = ', '.join(
                '(%s, %s, %s)' % ct for ct in sorted(definition_map)
            ) or 'none (no cluster drivers are loaded)'
            raise exception.ClusterTypeNotSupported(
                server_type=server_type,
                os=os,
                coe=coe,
                supported_cluster_types=supported)
        driver_info = definition_map[cluster_type]
        driver_name = driver_info['entry_point_name']
        beta = driver_info['class'].beta
        if (beta and
                driver_name not in CONF.drivers.enabled_beta_drivers):
            LOG.info(f"Driver {driver_name} is beta "
                     "and needs to be explicitly enabled with "
                     "[drivers]/enabled_beta_drivers.")
            raise exception.ClusterTypeBetaNotEnabled(
                server_type=server_type,
                os=os,
                coe=coe,
                driver_name=driver_name)
        # TODO(muralia): once --drivername is supported as an input during
        # cluster create, change the following line to use driver name for
        # loading.
        return driver.DriverManager("magnum.drivers",
                                    driver_info['entry_point_name']).driver()

    @classmethod
    def get_default_driver(cls):
        """Return the default driver name.

        Returns CONF.drivers.default_driver if set (validated against
        registered drivers), otherwise the name of the first alphabetically
        sorted available driver. Returns None if no drivers are available.
        """
        if CONF.drivers.default_driver:
            configured = CONF.drivers.default_driver
            available = {ep.name for ep, _ in cls.load_entry_points()}
            if configured not in available:
                LOG.error(
                    'Configured [drivers] default_driver %r is not a '
                    'registered driver. Available drivers: %s',
                    configured, sorted(available))
                raise exception.ClusterDriverNotSupported(
                    driver_name=configured)
            return configured
        entry_point_names = sorted(
            ep.name for ep, _ in cls.load_entry_points())
        if not entry_point_names:
            LOG.warning('No Magnum drivers are available and '
                        '[drivers] default_driver is not configured.')
            return None
        return entry_point_names[0]

    @classmethod
    def get_driver_for_cluster_template(cls, cluster_template):
        """Return the driver instance for the given ClusterTemplate."""
        driver_name = (
            cluster_template.driver
            if not isinstance(cluster_template, ovo_base.VersionedObject) or
            cluster_template.obj_attr_is_set('driver')
            else None
        )
        return cls.get_driver(cluster_template.server_type,
                              cluster_template.cluster_distro,
                              cluster_template.coe,
                              driver_name)

    @classmethod
    def get_driver_for_cluster(cls, context, cluster):
        if (isinstance(cluster, ovo_base.VersionedObject) and
                cluster.obj_attr_is_set('cluster_template') and
                cluster.cluster_template is not None and
                (not cluster.obj_attr_is_set('cluster_template_id') or
                 (cluster.cluster_template.obj_attr_is_set('uuid') and
                  cluster.cluster_template.uuid ==
                  cluster.cluster_template_id))):
            ct = cluster.cluster_template
        else:
            ct = cluster_template.ClusterTemplate.get_by_uuid(
                context, cluster.cluster_template_id)
        return cls.get_driver_for_cluster_template(ct)

    def update_cluster_status(self, context, cluster, use_admin_ctx=False):
        """Update the cluster status based on underlying orchestration

           This is an optional method if your implementation does not need
           to poll the orchestration for status updates (for example, your
           driver uses some notification-based mechanism instead).
        """
        return

    @property
    @abc.abstractmethod
    def provides(self):
        """return a list of (server_type, os, coe) tuples

           Returns a list of cluster configurations supported by this driver
        """
        raise NotImplementedError("Subclasses must implement 'provides'.")

    @abc.abstractmethod
    def create_cluster(self, context, cluster, cluster_create_timeout):
        raise NotImplementedError("Subclasses must implement "
                                  "'create_cluster'.")

    @abc.abstractmethod
    def update_cluster(self, context, cluster, scale_manager=None,
                       rollback=False):
        raise NotImplementedError("Subclasses must implement "
                                  "'update_cluster'.")

    def pre_delete_cluster(self, context, cluster):
        """Delete cloud resources before deleting the cluster.

        Specific driver could implement this method as needed.
        """
        return None

    @abc.abstractmethod
    def upgrade_cluster(self, context, cluster, cluster_template,
                        max_batch_size, nodegroup, scale_manager=None,
                        rollback=False):
        raise NotImplementedError("Subclasses must implement "
                                  "'upgrade_cluster'.")

    @abc.abstractmethod
    def delete_cluster(self, context, cluster):
        raise NotImplementedError("Subclasses must implement "
                                  "'delete_cluster'.")

    @abc.abstractmethod
    def resize_cluster(self, context, cluster, resize_manager,
                       node_count, nodes_to_remove, nodegroup=None):
        raise NotImplementedError("Subclasses must implement "
                                  "'resize_cluster'.")

    def validate_master_size(self, node_count):
        if node_count % 2 == 0 or node_count < 1:
            raise exception.MasterNGSizeInvalid(
                requested_size=node_count)

    def validate_master_resize(self, node_count):
        # Base driver does not support resizing masters.
        raise exception.MasterNGResizeNotSupported()

    def validate_cluster_template_create(self, context, cluster_template):
        """Validate a ClusterTemplate synchronously in magnum-api on create.

        Drivers can override this method and raise a MagnumException
        (such as InvalidParameterValue) to reject invalid requests with an
        HTTP 4xx response before the template is persisted.

        :param context: RequestContext for the API request.
        :param cluster_template: Populated, unsaved ClusterTemplate object.
        """
        return None

    def validate_cluster_template_update(self, context, cluster_template,
                                         changed_fields):
        """Validate a ClusterTemplate synchronously in magnum-api on update.

        :param context: RequestContext for the API request.
        :param cluster_template: ClusterTemplate object with patched values
                                 applied, not yet saved.
        :param changed_fields: Set of field names modified by the PATCH.
        """
        return None

    def validate_cluster_create(self, context, cluster,
                                master_count=None, node_count=None):
        """Validate a Cluster synchronously in magnum-api on create.

        :param context: RequestContext for the API request.
        :param cluster: Populated, unsaved Cluster object with
                        cluster.cluster_template loaded and inherited
                        template defaults/labels resolved.
        :param master_count: Requested initial control-plane node count.
        :param node_count: Requested initial default worker node count.
        """
        return None

    def validate_cluster_update(self, context, cluster, changed_fields,
                                node_count=None):
        """Validate a Cluster synchronously in magnum-api on update.

        :param context: RequestContext for the API request.
        :param cluster: Cloned Cluster object reflecting the proposed patched
                        attributes.
        :param changed_fields: Set of field names modified by the PATCH.
        :param node_count: Proposed target default worker node count.
        """
        return None

    def validate_cluster_resize(self, context, cluster, node_count,
                                nodes_to_remove, nodegroup):
        """Validate a Cluster resize request synchronously in magnum-api.

        :param context: RequestContext for the API request.
        :param cluster: Existing Cluster object.
        :param node_count: Requested target node count for the nodegroup.
        :param nodes_to_remove: List of instance IDs requested for removal.
        :param nodegroup: Target NodeGroup object being resized.
        """
        return None

    def validate_cluster_upgrade(self, context, cluster, cluster_template,
                                 max_batch_size, nodegroup):
        """Validate a Cluster upgrade request synchronously in magnum-api.

        :param context: RequestContext for the API request.
        :param cluster: Existing Cluster object.
        :param cluster_template: Target ClusterTemplate object for the upgrade.
        :param max_batch_size: Requested max_batch_size (or None).
        :param nodegroup: Target NodeGroup object being upgraded.
        """
        return None

    def validate_nodegroup_create(self, context, cluster, nodegroup):
        """Validate a NodeGroup synchronously in magnum-api on create.

        :param context: RequestContext for the API request.
        :param cluster: Parent Cluster object.
        :param nodegroup: Populated, unsaved NodeGroup object with inherited
                          cluster defaults/labels resolved.
        """
        return None

    def validate_nodegroup_update(self, context, cluster, nodegroup,
                                  changed_fields):
        """Validate a NodeGroup synchronously in magnum-api on update.

        :param context: RequestContext for the API request.
        :param cluster: Parent Cluster object.
        :param nodegroup: NodeGroup object with patched values applied, not
                          yet persisted.
        :param changed_fields: Set of field names modified by the PATCH.
        """
        return None

    @abc.abstractmethod
    def create_federation(self, context, federation):
        raise NotImplementedError("Subclasses must implement "
                                  "'create_federation'.")

    @abc.abstractmethod
    def update_federation(self, context, federation):
        raise NotImplementedError("Subclasses must implement "
                                  "'update_federation'.")

    @abc.abstractmethod
    def delete_federation(self, context, federation):
        raise NotImplementedError("Subclasses must implement "
                                  "'delete_federation'.")

    @abc.abstractmethod
    def create_nodegroup(self, context, cluster, nodegroup):
        raise NotImplementedError("Subclasses must implement "
                                  "'create_nodegroup'.")

    @abc.abstractmethod
    def update_nodegroup(self, context, cluster, nodegroup):
        raise NotImplementedError("Subclasses must implement "
                                  "'update_nodegroup'.")

    @abc.abstractmethod
    def delete_nodegroup(self, context, cluster, nodegroup):
        raise NotImplementedError("Subclasses must implement "
                                  "'delete_nodegroup'.")

    def rotate_credential(self, context, cluster):
        raise NotImplementedError(
            "Driver does not support credential rotate.")

    def get_monitor(self, context, cluster):
        """return the monitor with container data for this driver."""

        return None

    def get_scale_manager(self, context, osclient, cluster):
        """return the scale manager for this driver."""

        return None

    def rotate_ca_certificate(self, context, cluster):
        raise exception.NotSupported(
            "'rotate_ca_certificate' is not supported by this driver.")
